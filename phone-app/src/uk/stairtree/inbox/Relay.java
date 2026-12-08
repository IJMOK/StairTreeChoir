package uk.stairtree.inbox;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/** One message at a time, on a worker thread:
 *  1. POST {source, sender, text} to the add-on (X-Shared-Secret)
 *  2. send its reply back through WhatsApp's own reply action
 *  3. voice it: ask the add-on which scene lines need recording (/api/audio-needed: Holly announces,
 *     a character reads, others react), speak each in its character's Kokoro voice and upload it.
 *  Step 3 also runs every 15 s, for messages Rob approves by hand on the review page.
 *  (Android's own TTS is kept only for the voice tests on the settings screen.) */
final class Relay {
    private static Relay instance;
    private final Context ctx;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ScheduledExecutorService ticker = Executors.newSingleThreadScheduledExecutor();
    private final Map<Integer, Integer> failures = new HashMap<>();   // id -> failed attempts (worker thread only)
    private final ReplyGuard guard = new ReplyGuard();                // worker thread only
    private boolean polling;
    private Kokoro kokoro;
    private TextToSpeech tts;
    private volatile boolean ttsReady;

    private Relay(Context c) { ctx = c.getApplicationContext(); }

    static synchronized Relay get(Context c) {
        if (instance == null) instance = new Relay(c);
        return instance;
    }

    void submit(String sender, String text, Notification.Action reply) {
        worker.execute(() -> {
            try {
                process(sender, text, reply);
            } catch (Exception e) {
                Prefs.log(ctx, "error: " + e.getClass().getSimpleName() + " " + safe(e.getMessage()));
            }
        });
    }

    /** Start the 15 s check for hand-approved messages (once; safe to call again). */
    synchronized void startPolling() {
        if (polling) return;
        polling = true;
        ticker.scheduleWithFixedDelay(() -> worker.execute(this::pollAudio), 5, 15, TimeUnit.SECONDS);
    }

    private void pollAudio() {
        String secret = Prefs.secret(ctx);
        if (!Prefs.enabled(ctx) || secret.isEmpty()) return;
        try {
            JSONArray todo = new JSONArray(http("GET", "/api/audio-needed", null, null, secret));
            for (int i = 0; i < todo.length(); i++) {
                JSONObject m = todo.getJSONObject(i);
                int id = m.getInt("id");
                Integer failed = failures.get(id);
                if (failed != null && failed >= 3) continue;
                long t0 = System.currentTimeMillis();
                String line = "msg " + id;
                try {
                    line += ": " + recordScene(id, m.getJSONArray("lines"), secret);
                    line += " in " + (System.currentTimeMillis() - t0) / 100 / 10.0 + " s";
                } catch (Throwable e) {   // Throwable: a missing native library is an Error
                    failures.put(id, failed == null ? 1 : failed + 1);
                    line += ", voice FAILED (" + e.getClass().getSimpleName() + " " + safe(e.getMessage()) + ")";
                }
                Prefs.log(ctx, line);
            }
        } catch (Exception e) {
            android.util.Log.w("StairTreeInbox", "poll: " + e);   // add-on down etc.: quietly try again
        }
    }

    /** Speak each scene line in its character's voice and upload it; the add-on joins them. */
    private String recordScene(int id, JSONArray lines, String secret) throws Exception {
        if (kokoro == null) kokoro = new Kokoro(ctx);
        if (!kokoro.available()) throw new Exception("Kokoro model not on the phone");
        StringBuilder who = new StringBuilder();
        String result = "";
        for (int j = 0; j < lines.length(); j++) {
            JSONObject ln = lines.getJSONObject(j);
            File wav = new File(ctx.getCacheDir(), "line.wav");
            if (!kokoro.speak(ln.getString("text"), ln.getInt("sid"), (float) ln.getDouble("speed"),
                    ln.optString("lang", "en-gb"), wav)) {
                throw new Exception("Kokoro made no audio");
            }
            byte[] data = readAll(wav);
            wav.delete();
            result = http("POST", "/api/message/" + id + "/line/" + ln.getInt("n"), "audio/wav", data, secret);
            who.append(j == 0 ? "" : ", ").append(ln.getString("character"));
        }
        boolean complete = !result.isEmpty() && new JSONObject(result).optBoolean("complete");
        return who + (complete ? ": scene done" : ": lines sent") + " (" + kokoro.modelName() + ")";
    }

    /** The same line in every offline English voice (or every UK network voice), into
     *  Android/data/.../files/voices/ for adb pull. */
    void submitVoiceSamples(String text, boolean network) {
        worker.execute(() -> {
            try {
                if (!ensureTts()) return;
                File dir = new File(ctx.getExternalFilesDir(null), "voices");
                dir.mkdirs();
                int n = 0;
                for (Voice v : tts.getVoices()) {
                    if (!"en".equals(v.getLocale().getLanguage()) || v.isNetworkConnectionRequired() != network) continue;
                    if (network && !"GB".equals(v.getLocale().getCountry())) continue;   // network: UK only
                    tts.setVoice(v);
                    File f = speakToFile(text, "sample");
                    if (f == null) continue;
                    try (OutputStream os = new java.io.FileOutputStream(new File(dir, v.getName() + ".wav"))) {
                        os.write(readAll(f));   // copy: rename can't cross from internal storage to /sdcard
                    }
                    f.delete();
                    n++;
                }
                applyVoice();
                Prefs.log(ctx, "voice samples: " + n + " WAVs in files/voices");
            } catch (Exception e) {
                Prefs.log(ctx, "voice samples error: " + e.getClass().getSimpleName());
            }
        });
    }

    void submitTestSpeech(String text) {
        worker.execute(() -> {
            try {
                File f = speakToFile(text, "test");
                Prefs.log(ctx, "test speech: " + (f == null ? "failed" : f.length() / 1024 + " KB WAV"));
                if (f != null) f.delete();
            } catch (Exception e) {
                Prefs.log(ctx, "test speech error: " + e.getClass().getSimpleName());
            }
        });
    }

    private void process(String sender, String text, Notification.Action reply) throws Exception {
        String refused = guard.check(sender, text, System.currentTimeMillis());
        if (refused != null) {
            Prefs.log(ctx, "message dropped: " + refused);
            return;
        }
        String secret = Prefs.secret(ctx);
        if (secret.isEmpty()) {
            Prefs.log(ctx, "message ignored: no shared secret set");
            return;
        }
        JSONObject body = new JSONObject();
        body.put("source", "whatsapp");
        body.put("sender", sender);
        body.put("text", text);
        JSONObject out = new JSONObject(http("POST", "/api/message", "application/json",
                body.toString().getBytes(StandardCharsets.UTF_8), secret));
        String id = out.isNull("id") ? null : String.valueOf(out.getInt("id"));
        String status = out.optString("status");
        String replyText = out.optString("reply");
        String speak = out.optString("speak");
        String line = "msg " + (id == null ? "-" : id) + " " + status;

        if (!replyText.isEmpty()) {
            guard.replied(replyText, System.currentTimeMillis());   // before sending, so its echo is caught
            if (sendReply(reply, replyText)) line += ", replied";
        }

        Prefs.log(ctx, line);
        if (id != null && !speak.isEmpty()) pollAudio();   // approved on arrival: voice it now
    }

    private boolean sendReply(Notification.Action action, String text) {
        try {
            RemoteInput[] inputs = action.getRemoteInputs();
            Intent intent = new Intent();
            Bundle results = new Bundle();
            for (RemoteInput ri : inputs) results.putCharSequence(ri.getResultKey(), text);
            RemoteInput.addResultsToIntent(inputs, intent, results);
            action.actionIntent.send(ctx, 0, intent);
            return true;
        } catch (PendingIntent.CanceledException e) {
            Prefs.log(ctx, "reply failed: the notification had gone");
            return false;
        }
    }

    // ---- speech --------------------------------------------------------------------------

    private synchronized boolean ensureTts() throws InterruptedException {
        if (tts != null && ttsReady) return true;
        CountDownLatch ready = new CountDownLatch(1);
        tts = new TextToSpeech(ctx, status -> {
            ttsReady = status == TextToSpeech.SUCCESS;
            ready.countDown();
        });
        ready.await(20, TimeUnit.SECONDS);
        if (!ttsReady) {
            Prefs.log(ctx, "TTS engine did not start");
            return false;
        }
        applyVoice();
        return true;
    }

    private void applyVoice() {
        String wanted = Prefs.voice(ctx);
        if (!wanted.isEmpty() && tts.getVoices() != null) {
            for (Voice v : tts.getVoices()) {
                if (v.getName().equals(wanted)) {
                    tts.setVoice(v);
                    return;
                }
            }
            Prefs.log(ctx, "voice " + wanted + " not found, using UK English");
        }
        tts.setLanguage(Locale.UK);
    }

    /** Voice names the engine offers for English, for the settings screen. */
    String englishVoices() throws InterruptedException {
        if (!ensureTts()) return "TTS engine did not start";
        StringBuilder sb = new StringBuilder();
        for (Voice v : tts.getVoices()) {
            Locale l = v.getLocale();
            if (!"en".equals(l.getLanguage())) continue;
            boolean offline = !v.isNetworkConnectionRequired();
            sb.append(v.getName()).append(offline ? "  (offline)" : "  (network)").append('\n');
        }
        return sb.toString();
    }

    void reloadVoice() {
        worker.execute(() -> { if (tts != null && ttsReady) applyVoice(); });
    }

    private File speakToFile(String text, String name) throws InterruptedException {
        if (!ensureTts()) return null;
        File out = new File(ctx.getCacheDir(), name + ".wav");
        CountDownLatch done = new CountDownLatch(1);
        final boolean[] ok = {false};
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) {}
            @Override public void onDone(String id) { ok[0] = true; done.countDown(); }
            @Override public void onError(String id) { done.countDown(); }
        });
        int r = tts.synthesizeToFile(text, new Bundle(), out, name);
        if (r != TextToSpeech.SUCCESS) return null;
        done.await(60, TimeUnit.SECONDS);
        return ok[0] && out.length() > 44 ? out : null;
    }

    // ---- http ------------------------------------------------------------------------------

    private String http(String method, String path, String type, byte[] body, String secret) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(Prefs.url(ctx) + path).openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(60000);   // the AI check can take a few seconds
        c.setRequestMethod(method);
        c.setRequestProperty("X-Shared-Secret", secret);
        if (body != null) {   // GET must not set doOutput: HttpURLConnection would turn it into a POST
            c.setRequestProperty("Content-Type", type);
            c.setDoOutput(true);
            try (OutputStream os = c.getOutputStream()) { os.write(body); }
        }
        int code = c.getResponseCode();
        InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
        String resp = in == null ? "" : new String(readAll(in), StandardCharsets.UTF_8);
        c.disconnect();
        if (code >= 400) throw new Exception("HTTP " + code + " on " + path);
        return resp;
    }

    private static byte[] readAll(File f) throws Exception {
        try (InputStream in = new FileInputStream(f)) { return readAll(in); }
    }

    private static byte[] readAll(InputStream in) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        return bo.toByteArray();
    }

    private static String safe(String s) {
        if (s == null) return "";
        return s.replaceAll("\\+?\\d[\\d ]{6,}", "<number>");   // keep numbers out of the log
    }
}
