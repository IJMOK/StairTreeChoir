package uk.stairtree.inbox;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Settings and status. Also takes settings from adb:
 *  am start -n uk.stairtree.inbox/.MainActivity --es url http://... --es secret ... --es voice ...
 *  and --es samples "some text" (that line in every offline English voice, to files/voices/;
 *  add --ez network true for the UK network voices). */
public class MainActivity extends Activity {
    private EditText url, secret, voice;
    private CheckBox enabled;
    private TextView status;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        applyExtras(getIntent());
        Relay.get(this).startPolling();

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        col.setPadding(pad, pad * 2, pad, pad);

        col.addView(label("Stair Tree Inbox: relays WhatsApp messages to the trees"));
        url = field(col, "Message service URL", Prefs.url(this), InputType.TYPE_TEXT_VARIATION_URI);
        secret = field(col, "Shared secret", Prefs.secret(this),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        voice = field(col, "Voice name (blank = UK English default)", Prefs.voice(this), InputType.TYPE_CLASS_TEXT);
        enabled = new CheckBox(this);
        enabled.setText("Relay messages");
        enabled.setChecked(Prefs.enabled(this));
        col.addView(enabled);

        col.addView(button("Save", v -> {
            save();
            refresh();
        }));
        col.addView(button("Notification access…", v ->
                startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))));
        col.addView(button("Test voice (makes a WAV)", v -> {
            save();
            Relay.get(this).submitTestSpeech("Merry Christmas from the Stair Tree Choir!");
            status.postDelayed(this::refresh, 4000);
        }));
        col.addView(button("List English voices", v -> new Thread(() -> {
            String list;
            try { list = Relay.get(this).englishVoices(); } catch (InterruptedException e) { list = "interrupted"; }
            String shown = list;
            runOnUiThread(() -> status.setText(shown));
        }).start()));
        col.addView(button("Refresh status", v -> refresh()));

        status = label("");
        status.setTextIsSelectable(true);
        col.addView(status);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(col);
        setContentView(scroll);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        applyExtras(intent);
        recreate();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void applyExtras(Intent i) {
        if (i == null) return;
        android.content.SharedPreferences.Editor e = Prefs.get(this).edit();
        boolean changed = false;
        for (String k : new String[]{"url", "secret", "voice"}) {
            String v = i.getStringExtra(k);
            if (v != null) { e.putString(k, v.trim()); changed = true; }
        }
        if (i.hasExtra("enabled")) { e.putBoolean("enabled", i.getBooleanExtra("enabled", true)); changed = true; }
        String samples = i.getStringExtra("samples");
        if (samples != null && !samples.trim().isEmpty()) Relay.get(this).submitVoiceSamples(samples.trim(), i.getBooleanExtra("network", false));
        if (changed) {
            e.apply();
            Relay.get(this).reloadVoice();
            Prefs.log(this, "settings changed over adb");
        }
    }

    private void save() {
        Prefs.get(this).edit()
                .putString("url", url.getText().toString().trim())
                .putString("secret", secret.getText().toString().trim())
                .putString("voice", voice.getText().toString().trim())
                .putBoolean("enabled", enabled.isChecked())
                .apply();
        Relay.get(this).reloadVoice();
    }

    private void refresh() {
        String flat = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
        boolean access = flat != null && flat.contains(new ComponentName(this, InboxListener.class).flattenToString());
        status.setText((access ? "Notification access: ON\n" : "Notification access: OFF (tap the button above)\n")
                + (Prefs.secret(this).isEmpty() ? "Shared secret: NOT SET\n" : "Shared secret: set\n")
                + "\n" + Prefs.logText(this));
    }

    private TextView label(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(16);
        return t;
    }

    private EditText field(LinearLayout col, String hint, String value, int type) {
        col.addView(label(hint));
        EditText e = new EditText(this);
        e.setInputType(type);
        e.setText(value);
        e.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        col.addView(e);
        return e;
    }

    private Button button(String s, android.view.View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(s);
        b.setOnClickListener(l);
        return b;
    }
}
