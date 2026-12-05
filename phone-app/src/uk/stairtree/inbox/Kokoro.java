package uk.stairtree.inbox;

import android.content.Context;

import com.k2fsa.sherpa.onnx.GeneratedAudio;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;

import java.io.File;

/** Kokoro v1.0 (int8, multi-language) run on the phone by sherpa-onnx: one voice per character,
 *  chosen by speaker number (data/voices.json "kokoro"). The model lives in the app's own folder,
 *  Android/data/uk.stairtree.inbox/files/kokoro/ (pushed by tools/phone_voice_model.py), and is
 *  loaded once and kept, so each line takes a second or two. Call only from the worker thread. */
final class Kokoro {
    private final File dir;
    private OfflineTts tts;

    Kokoro(Context c) { dir = new File(c.getExternalFilesDir(null), "kokoro"); }

    boolean available() { return new File(dir, "model.int8.onnx").exists(); }

    private OfflineTts engine() {
        if (tts != null) return tts;
        OfflineTtsKokoroModelConfig k = new OfflineTtsKokoroModelConfig();
        k.setModel(path("model.int8.onnx"));
        k.setVoices(path("voices.bin"));
        k.setTokens(path("tokens.txt"));
        k.setDataDir(path("espeak-ng-data"));
        k.setDictDir(path("dict"));
        k.setLexicon(path("lexicon-gb-en.txt") + "," + path("lexicon-zh.txt"));   // British pronunciations
        k.setLang("en-gb");
        OfflineTtsModelConfig m = new OfflineTtsModelConfig();
        m.setKokoro(k);
        m.setNumThreads(4);
        m.setProvider("cpu");
        OfflineTtsConfig cfg = new OfflineTtsConfig();
        cfg.setModel(m);
        cfg.setMaxNumSentences(1);
        tts = new OfflineTts(null, cfg);   // no AssetManager: the files are on disk
        return tts;
    }

    /** Speak `text` in voice `sid` at `speed` into `out` (16-bit WAV). */
    boolean speak(String text, int sid, float speed, File out) {
        GeneratedAudio a = engine().generate(text, sid, speed);
        return a.getSamples().length > 0 && a.save(out.getAbsolutePath());
    }

    private String path(String name) { return new File(dir, name).getAbsolutePath(); }
}
