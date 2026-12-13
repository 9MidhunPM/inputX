package inputx;

import java.util.HashMap;

/** One client connection. Only a member of the latest on-screen list can
 * become a pin. Keep the actual object so reusing an entity ID cannot
 * transfer the pin to a new animal. */
final class AnimalPin<T> {
    private final HashMap<Integer,T> candidates = new HashMap<>();
    private long frame, seen;
    private T selected;

    void begin(long tick) {
        candidates.clear();
        frame = tick;
    }

    void offer(int entity, T object) {
        candidates.put(entity, object);
    }

    boolean lock(long now, long requested, int entity, int stamp, T current) {
        boolean ok = current != null && requested == frame && now > frame && now - frame <= 3
                && candidates.get(entity) == current && System.identityHashCode(current) == stamp;
        clear();
        if (ok) {
            selected = current;
            seen = now;
        }
        return ok;
    }

    T target() { return selected; }

    void sighted(long tick) { seen = tick; }

    void expire(long tick) {
        if (tick < frame || tick - frame > 3) candidates.clear();
        if (selected != null && (tick < seen || tick - seen > 80)) selected = null;
    }

    void clear() {
        candidates.clear();
        selected = null;
    }
}
