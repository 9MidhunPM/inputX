package inputx;

import net.minecraft.client.Minecraft;

/** Ease normal relative look input over rendered frames. Permission lasts one short lease. */
final class Camera {
    static boolean active;
    private static long start, permit;
    private static double duration, yaw, pitch, dx, dy;
    private static float lastYaw, lastPitch;

    static boolean begin(Minecraft mc, double x, double y) {
        if (!Double.isFinite(x) || !Double.isFinite(y) || Math.abs(x)>180.01 || Math.abs(y)>180) return false;
        yaw = lastYaw = mc.player.getYRot();
        pitch = lastPitch = mc.player.getXRot();
        dx = x;
        dy = y;
        if (Math.abs(pitch+dy)>90.01) return false;
        start = permit = System.nanoTime();
        duration = (75 + Math.hypot(x,y)*3.1)*1e6;
        active = true;
        return true;
    }

    static void renew() {
        if (active) permit = System.nanoTime();
    }

    static void frame(Minecraft mc) {
        if (!active) return;
        long now = System.nanoTime();
        if (now - permit > 95000000L || !LocalView.available(mc)
                || Math.abs(mc.player.getYRot()-lastYaw) > .5 || Math.abs(mc.player.getXRot()-lastPitch) > .5) {
            active = false;
            return;
        }
        double t = Math.min(1., (now-start)/duration);
        double u = t*t*(3-2*t);
        double x = yaw+dx*u-lastYaw, y = pitch+dy*u-lastPitch;
        // Same degrees-per-unit as Minecraft's own mouse handler.
        mc.player.turn(x/.15, y/.15);
        lastYaw = mc.player.getYRot();
        lastPitch = mc.player.getXRot();
        if (t >= 1.) active = false;
    }
}
