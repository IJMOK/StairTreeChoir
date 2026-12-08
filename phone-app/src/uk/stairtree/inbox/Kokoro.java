package uk.stairtree.inbox;

import android.content.Context;

import com.k2fsa.sherpa.onnx.GeneratedAudio;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;

import java.io.File;
import java.util.HashMap;
import java.util.Map;

/** Kokoro v1.0 (multi-language; the full model.onnx if present, else model.int8.onnx, whose
 *  quantisation adds a 4.8 kHz whine) run on the phone by sherpa-onnx: one voice per character,
 *  chosen by speaker number (data/voices.json "kokoro"). The model lives in the app's own folder,
 *  Android/data/uk.stairtree.inbox/files/kokoro/ (pushed by tools/phone_voice_model.py), and is
 *  loaded once and kept, so each line takes a second or two. One engine per pronunciation (en-gb
 *  for the British voices, en-us for the American ones), loaded the first time it's needed.
 *  Call only from the worker thread. */
final class Kokoro {
    private final File dir;
    private final Map<String, OfflineTts> engines = new HashMap<>();

    Kokoro(Context c) { dir = new File(c.getExternalFilesDir(null), "kokoro"); }

    boolean available() { return model() != null; }

    String modelName() { File m = model(); return m == null ? "none" : m.getName(); }

    private File model() {
        for (String name : new String[]{"model.onnx", "model.int8.onnx"}) {
            File f = new File(dir, name);
            if (f.exists()) return f;
        }
        return null;
    }

    private OfflineTts engine(String lang) {
        if (!"en-us".equals(lang)) lang = "en-gb";
        OfflineTts tts = engines.get(lang);
        if (tts != null) return tts;
        OfflineTtsKokoroModelConfig k = new OfflineTtsKokoroModelConfig();
        k.setModel(model().getAbsolutePath());
        k.setVoices(path("voices.bin"));
        k.setTokens(path("tokens.txt"));
        k.setDataDir(path("espeak-ng-data"));
        k.setDictDir(path("dict"));
        String lexicon = "en-us".equals(lang) ? "lexicon-us-en.txt" : "lexicon-gb-en.txt";
        k.setLexicon(path(lexicon) + "," + path("lexicon-zh.txt"));
        k.setLang(lang);
        OfflineTtsModelConfig m = new OfflineTtsModelConfig();
        m.setKokoro(k);
        m.setNumThreads(4);
        m.setProvider("cpu");
        OfflineTtsConfig cfg = new OfflineTtsConfig();
        cfg.setModel(m);
        cfg.setMaxNumSentences(1);
        tts = new OfflineTts(null, cfg);   // no AssetManager: the files are on disk
        engines.put(lang, tts);
        return tts;
    }

    /** Speak `text` in voice `sid` at `speed`, with `lang` pronunciation, into `out` (16-bit WAV). */
    boolean speak(String text, int sid, float speed, String lang, File out) {
        GeneratedAudio a = engine(lang).generate(text, sid, speed);
        return a.getSamples().length > 0 && a.save(out.getAbsolutePath());
    }

    private String path(String name) { return new File(dir, name).getAbsolutePath(); }
}
