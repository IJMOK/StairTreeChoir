package uk.stairtree.inbox;

import android.app.Notification;
import android.app.Person;
import android.app.RemoteInput;
import android.os.Bundle;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import java.util.LinkedHashSet;
import java.util.Iterator;

/** Reads WhatsApp notifications and hands each new incoming one-to-one message to Relay.
 *  Skips group chats, summaries, our own replies (sender null in MessagingStyle) and anything
 *  without a reply action (WhatsApp's own status notifications). */
public class InboxListener extends NotificationListenerService {
    private static final String[] PACKAGES = {"com.whatsapp", "com.whatsapp.w4b"};
    private static final int SEEN_MAX = 300;
    private final LinkedHashSet<String> seen = new LinkedHashSet<>();
    private long startedAt;

    @Override
    public void onListenerConnected() {
        startedAt = System.currentTimeMillis();
        Prefs.log(this, "listening for WhatsApp messages");
        Relay.get(this).startPolling();
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (!isWatched(sbn.getPackageName()) || !Prefs.enabled(this)) return;
        Notification n = sbn.getNotification();
        if ((n.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;
        Bundle extras = n.extras;
        if (extras.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION, false)) return;

        Notification.Action reply = findReplyAction(n);
        if (reply == null) return;

        CharSequence title = extras.getCharSequence(Notification.EXTRA_CONVERSATION_TITLE);
        if (title == null) title = extras.getCharSequence(Notification.EXTRA_TITLE);
        String conversation = title == null ? "" : title.toString();

        Parcelable[] messages = extras.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (messages != null && messages.length > 0) {
            for (Parcelable p : messages) {
                if (!(p instanceof Bundle)) continue;
                Bundle m = (Bundle) p;
                CharSequence text = m.getCharSequence("text");
                long time = m.getLong("time", 0);
                boolean fromOther = m.getCharSequence("sender") != null || m.getParcelable("sender_person", Person.class) != null;
                if (text == null || !fromOther) continue;           // null sender = our own reply
                if (time != 0 && time < startedAt - 60_000) continue; // backlog from before we started
                handle(conversation, text.toString(), time, reply);
            }
        } else {
            CharSequence text = extras.getCharSequence(Notification.EXTRA_TEXT);
            if (text != null) handle(conversation, text.toString(), n.when, reply);
        }
    }

    private void handle(String sender, String text, long time, Notification.Action reply) {
        String key = sender.hashCode() + ":" + time + ":" + text.hashCode();
        synchronized (seen) {
            if (!seen.add(key)) return;
            if (seen.size() > SEEN_MAX) {
                Iterator<String> it = seen.iterator();
                it.next();
                it.remove();
            }
        }
        Relay.get(this).submit(sender, text, reply);
    }

    private static boolean isWatched(String pkg) {
        for (String p : PACKAGES) if (p.equals(pkg)) return true;
        return false;
    }

    static Notification.Action findReplyAction(Notification n) {
        if (n.actions == null) return null;
        for (Notification.Action a : n.actions) {
            RemoteInput[] inputs = a.getRemoteInputs();
            if (inputs != null && inputs.length > 0 && a.actionIntent != null) return a;
        }
        return null;
    }
}
