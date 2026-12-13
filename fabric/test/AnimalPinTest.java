package inputx;

import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/** No live player or game controls. Exercise the observation lease and ray filter. */
public final class AnimalPinTest {
    private static void check(boolean ok, String label) {
        if (!ok) throw new AssertionError(label);
    }

    public static void main(String[] args) {
        var pin = new AnimalPin<Object>();
        var sheep = new Object();
        var other = new Object();
        int stamp = System.identityHashCode(sheep);
        pin.begin(1);
        check(!pin.lock(2, 1, 17, stamp, sheep), "Missing observation");
        pin.begin(2);
        pin.offer(17, sheep);
        check(!pin.lock(3, 2, 17, stamp, other), "Reused entity number");
        pin.begin(3);
        pin.offer(17, sheep);
        check(!pin.lock(4, 3, 17, stamp + 1, sheep), "Changed stamp");
        pin.begin(4);
        pin.offer(17, sheep);
        check(!pin.lock(8, 4, 17, stamp, sheep), "Expired observation");
        pin.begin(9);
        pin.offer(17, sheep);
        pin.begin(10);
        check(!pin.lock(11, 10, 17, stamp, sheep), "Older frame");
        pin.begin(12);
        pin.offer(17, sheep);
        check(pin.lock(15, 12, 17, stamp, sheep), "Visible selection");
        pin.begin(16);
        pin.offer(17, other);
        pin.expire(30);
        check(pin.target() == sheep, "Offscreen selection stays fixed");
        pin.sighted(30);
        pin.expire(110);
        check(pin.target() == sheep, "Fresh sight extends tracking");
        pin.expire(111);
        check(pin.target() == null, "Lost animal expires");
        pin.begin(112);
        pin.offer(17, sheep);
        check(pin.lock(113, 112, 17, stamp, sheep), "New visible request");
        pin.clear();
        check(pin.target() == null && !pin.lock(114, 112, 17, stamp, sheep), "No pin across a reset");

        var body = new AABB(4,0,4,5,1.4,5);
        var eyes = new Vec3(4.5,1.2,4.5);
        check(Livestock.sightline(body, eyes, false, p -> false, p -> true) == null,
                "Cannot discover a new offscreen animal");
        check(Livestock.sightline(body, eyes, true, p -> false, p -> true).equals(body.getCenter()),
                "Keep a clear ray behind the camera");
        check(Livestock.sightline(body, eyes, true, p -> false, p -> false) == null,
                "No sight behind solid ground");
        check(Livestock.sightline(body, eyes, true, p -> false, p -> p.y > 1).equals(eyes),
                "Partial obstruction leaves the head visible");
        System.out.println("InputX animal tracking checks passed");
    }
}
