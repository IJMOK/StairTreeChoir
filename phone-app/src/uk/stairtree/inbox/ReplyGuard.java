package uk.stairtree.inbox;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;

/** Stops the phone ever talking to itself or flooding anyone (6 Dec 2026: our own replies were
 *  read back as new messages and answered ~90 times in 20 s). Two checks, used on the worker thread:
 *  - echo: text we replied with in the last 10 minutes is never treated as a new message;
 *  - rate: at most one message per sender every 30 s, 5 per sender an hour, 40 an hour in all.
 *  Anything refused is dropped (not sent to the add-on, not answered). */
final class ReplyGuard {
    static final long ECHO_MS = 10 * 60_000L;
    static final long GAP_MS = 30_000L;
    static final int PER_SENDER_HOUR = 5;
    static final int ALL_HOUR = 40;
    private static final long HOUR = 3_600_000L;

    private final Map<String, Long> sentReplies = new HashMap<>();      // reply text -> when sent
    private final Map<String, Deque<Long>> bySender = new HashMap<>();
    private final Deque<Long> all = new ArrayDeque<>();

    /** Null if the message may go ahead (and it's counted), else why not. */
    String check(String sender, String text, long now) {
        prune(now);
        Long sent = sentReplies.get(norm(text));
        if (sent != null) return "echo of our own reply";
        Deque<Long> times = bySender.computeIfAbsent(sender, k -> new ArrayDeque<>());
        if (!times.isEmpty() && now - times.peekLast() < GAP_MS) return "rate limit (30 s)";
        if (times.size() >= PER_SENDER_HOUR) return "rate limit (per sender)";
        if (all.size() >= ALL_HOUR) return "rate limit (all)";
        times.addLast(now);
        all.addLast(now);
        return null;
    }

    void replied(String text, long now) { sentReplies.put(norm(text), now); }

    private void prune(long now) {
        sentReplies.values().removeIf(t -> now - t > ECHO_MS);
        while (!all.isEmpty() && now - all.peekFirst() > HOUR) all.removeFirst();
        for (Iterator<Deque<Long>> it = bySender.values().iterator(); it.hasNext(); ) {
            Deque<Long> d = it.next();
            while (!d.isEmpty() && now - d.peekFirst() > HOUR) d.removeFirst();
            if (d.isEmpty()) it.remove();
        }
    }

    private static String norm(String s) { return s.trim().replaceAll("\\s+", " "); }
}
