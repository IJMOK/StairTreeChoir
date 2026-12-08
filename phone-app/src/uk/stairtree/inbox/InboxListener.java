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
 *  Skips group chats, summaries, our own replies (see fromOther) and anything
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

        // Who "we" are in this conversation: WhatsApp puts our own replies back into the notification
        // with this person (or a "You" name) as the sender (6 Dec 2026: treating those as incoming
        // made a reply loop), so a message only counts if its sender is someone else.
        Person me = extras.getParcelable(Notification.EXTRA_MESSAGING_PERSON, Person.class);
        CharSequence selfName = extras.getCharSequence(Notification.EXTRA_SELF_DISPLAY_NAME);

        Parcelable[] messages = extras.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (messages != null && messages.length > 0) {
            for (Parcelable p : messages) {
                if (!(p instanceof Bundle)) continue;
                Bundle m = (Bundle) p;
                CharSequence text = m.getCharSequence("text");
                long time = m.getLong("time", 0);
                if (text == null || !fromOther(m, me, selfName)) continue;
                if (time != 0 && time < startedAt - 60_000) continue; // backlog from before we started
                // The message's own sender, not the notification title: WhatsApp retitles the
                // notification "You" once we reply, which made the same message look new (6 Dec 2026).
                handle(senderOf(m, conversation), text.toString(), time, reply);
            }
        } else {
            CharSequence text = extras.getCharSequence(Notification.EXTRA_TEXT);
            boolean ours = conversation.isEmpty() || "you".equalsIgnoreCase(conversation.trim())
                    || (selfName != null && conversation.trim().equals(selfName.toString().trim()));
            if (text != null && !ours) handle(conversation, text.toString(), n.when, reply);
        }
    }

    private void handle(String sender, String text, long time, Notification.Action reply) {
        // A message is the same message whoever the notification says it's from: by time + text.
        String key = time != 0 ? time + ":" + text.hashCode() : sender.hashCode() + ":" + text.hashCode();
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

    private static String senderOf(Bundle m, String fallback) {
        Person p = m.getParcelable("sender_person", Person.class);
        CharSequence name = p != null && p.getName() != null ? p.getName() : m.getCharSequence("sender");
        return name == null ? fallback : name.toString().trim();
    }

    /** True only when the message has a sender and it isn't us. */
    static boolean fromOther(Bundle m, Person me, CharSequence selfName) {
        Person p = m.getParcelable("sender_person", Person.class);
        CharSequence name = p != null ? p.getName() : m.getCharSequence("sender");
        if (p == null && name == null) return false;                       // no sender: our own
        if (p != null && me != null) {
            if (p.getKey() != null && p.getKey().equals(me.getKey())) return false;
            if (p.getKey() == null && me.getKey() == null && same(p.getName(), me.getName())) return false;
        }
        if (same(name, selfName) || (me != null && same(name, me.getName()))) return false;
        return name == null || !"you".equalsIgnoreCase(name.toString().trim());
    }

    private static boolean same(CharSequence a, CharSequence b) {
        return a != null && b != null && a.toString().trim().equals(b.toString().trim());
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
