package uk.stairtree.inbox;

import android.content.Context;
import android.content.SharedPreferences;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Settings (set on the screen or over adb) and a short status log. The log never holds
 *  phone numbers or message text: only ids, outcomes and errors. */
final class Prefs {
    static final String DEFAULT_URL = "http://192.168.0.100:8099";
    private static final int LOG_LINES = 40;

    private Prefs() {}

    static SharedPreferences get(Context c) {
        return c.getSharedPreferences("inbox", Context.MODE_PRIVATE);
    }

    static String url(Context c) { return get(c).getString("url", DEFAULT_URL); }
    static String secret(Context c) { return get(c).getString("secret", ""); }
    static String voice(Context c) { return get(c).getString("voice", ""); }
    static boolean enabled(Context c) { return get(c).getBoolean("enabled", true); }

    static synchronized void log(Context c, String line) {
        String stamp = new SimpleDateFormat("dd MMM HH:mm:ss", Locale.UK).format(new Date());
        String old = get(c).getString("log", "");
        String[] lines = (stamp + "  " + line + "\n" + old).split("\n");
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < Math.min(lines.length, LOG_LINES); i++) sb.append(lines[i]).append('\n');
        get(c).edit().putString("log", sb.toString()).apply();
        android.util.Log.i("StairTreeInbox", line);
    }

    static String logText(Context c) { return get(c).getString("log", ""); }
}
