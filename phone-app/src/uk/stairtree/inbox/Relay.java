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

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** One message at a time, on a worker thread:
 *  1. POST {source, sender, text} to the add-on (X-Shared-Secret)
 *  2. send its reply back through WhatsApp's own reply action
 *  3. if approved, speak `speak` to a WAV with the phone's TTS (Google voices) and upload it. */
final class Relay {
    private static Relay instance;
    private final Context ctx;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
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

        if (!replyText.isEmpty() && sendReply(reply, replyText)) line += ", replied";

        if (id != null && !speak.isEmpty()) {
            File wav = speakToFile(speak, "msg-" + id);
            if (wav == null) {
                line += ", speech FAILED";
            } else {
                byte[] data = readAll(wav);
                wav.delete();
                http("POST", "/api/message/" + id + "/audio", "audio/wav", data, secret);
                line += ", audio " + data.length / 1024 + " KB";
            }
        }
        Prefs.log(ctx, line);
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
        c.setRequestProperty("Content-Type", type);
        c.setRequestProperty("X-Shared-Secret", secret);
        c.setDoOutput(true);
        try (OutputStream os = c.getOutputStream()) { os.write(body); }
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
