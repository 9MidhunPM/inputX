package inputx;

import java.util.Locale;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Vector4f;

/** Client-only cue for one requested action. Never reads blocks or issues input. */
public final class Hud {
    private static final int MINT = 0xFF72F4C4, BLUE = 0xFF93D4FF, INK = 0xFF0A1420;
    private static final long LEASE = 1_800_000_000L, LIMIT = 12_000_000_000L;
    private static Cue current;
    private static long started, last, revisedUntil;

    private Hud() {}

    record Cue(String stage, String title, Vec3 goal, int step, int total, RouteTrail route) {}
    record Marker(int x, int y, String direction) {}

    static Cue parse(String payload) {
        if (payload == null || payload.length() > 150 || payload.equals("-")) return null;
        String[] a = payload.split(" ", -1);
        if (a.length != 2 && a.length != 5 && a.length != 6) return null;
        if (a[0].length() > 26 || a[1].length() > 64) return null;
        for (int i = 0; i <= 1; i++)
            if (!a[i].matches("[a-zA-Z0-9_.,/+()!?'%#-]+")) return null;
        Vec3 point = null;
        if (a.length >= 5) {
            for (int i = 2; i <= 4; i++) {
                if (!a[i].matches("-?[0-9]{1,8}[.][0-9]{3}") || Math.abs(Double.parseDouble(a[i])) > 30_000_000)
                    return null;
            }
            point = new Vec3(Double.parseDouble(a[2]), Double.parseDouble(a[3]), Double.parseDouble(a[4]));
        }
        String stage = a[0].replace('_', ' ');
        int step = 0, total = 0;
        if (stage.matches("[1-5]/[2-5] .+")) {
            step = stage.charAt(0) - '0';
            total = stage.charAt(2) - '0';
            if (step > total) return null;
        }
        RouteTrail route = a.length == 6 ? RouteTrail.decode(a[5]) : null;
        if (a.length == 6 && route == null) return null;
        return new Cue(stage, a[1].replace('_', ' '), point, step, total, route);
    }

    public static void update(Minecraft mc, String payload) {
        Cue next = LocalView.available(mc) ? parse(payload) : null;
        long now = System.nanoTime();
        if (next == null || next.route == null || current == null || current.route == null
                || !fresh(now-started, now-last) || next.step != current.step
                || !next.goal.equals(current.goal)) {
            revisedUntil = 0;
        } else if (next.route.divertedFrom(current.route)) {
            revisedUntil = now + 1_450_000_000L;
        }
        current = next;
        started = last = now;
    }

    public static void clear() {
        current = null;
        revisedUntil = 0;
    }

    static boolean fresh(long lifetime, long silence) {
        return lifetime >= 0 && lifetime < LIMIT && silence >= 0 && silence < LEASE;
    }

    public static void pulse() {
        if (current == null) return;
        long now = System.nanoTime();
        if (fresh(now - started, now - last)) last = now;
        else clear();
    }

    // Camera-relative coordinates preserve precision near the world border.
    // Off-screen goals get a direction label instead of a misleading marker.
    static Marker project(Vector4f clip, int w, int h) {
        if (clip.w <= .05f) return new Marker(0, 0, "Behind");
        int x = Math.round((1 + clip.x / clip.w) * w / 2);
        int y = Math.round((1 - clip.y / clip.w) * h / 2);
        if (x < 10) return new Marker(0, 0, "Left");
        if (x > w - 10) return new Marker(0, 0, "Right");
        if (y < 10) return new Marker(0, 0, "Above");
        if (y > h - 52) return new Marker(0, 0, "Below");
        String facing = Math.abs(x-w/2) < w/12 ? "Ahead" : x < w/2 ? "Left" : "Right";
        return new Marker(x, y, facing);
    }

    private static void bracket(GuiGraphicsExtractor g, Marker at) {
        if (at.x == 0) return;
        // Keep the middle open for the vanilla reticle and block damage.
        for (int sx = -1; sx <= 1; sx += 2) {
            for (int sy = -1; sy <= 1; sy += 2) {
                int x = at.x + sx*8, y = at.y + sy*8;
                int left = Math.min(x, x-sx*4), top = Math.min(y, y-sy*4);
                g.fill(left-1, y-1, left+6, y+2, INK);
                g.fill(x-1, top-1, x+2, top+6, INK);
                g.fill(left, y, left+5, y+1, MINT);
                g.fill(x, top, x+1, top+5, MINT);
            }
        }
    }

    private static String fit(Font font, String label, int max) {
        if (font.width(label) <= max) return label;
        return font.plainSubstrByWidth(label, Math.max(0, max-font.width("..."))) + "...";
    }

    public static void draw(Minecraft mc, GuiGraphicsExtractor g) {
        Cue cue = current;
        if (cue == null) return;
        long now = System.nanoTime();
        if (!fresh(now-started, now-last) || !LocalView.available(mc)) {
            clear();
            return;
        }
        if (mc.gui.hud.isHidden() || g.guiWidth() < 240 || g.guiHeight() < 154) return;

        int width = Math.min(172, g.guiWidth()/2 - 14);
        int x = 7, y = g.guiHeight() - 91;
        String info = "";
        boolean revised = now < revisedUntil;
        g.nextStratum();
        if (cue.goal != null) {
            var camera = mc.gameRenderer.mainCamera();
            if (!camera.isInitialized() || camera.entity() != mc.player || camera.isDetached()) return;
            Vec3 delta = cue.goal.subtract(camera.position());
            Matrix4f matrix = camera.getViewRotationProjectionMatrix(new Matrix4f());
            Vector4f clip = RouteTrail.clip(matrix, delta);
            Marker marker = project(clip, g.guiWidth(), g.guiHeight());
            if (cue.route != null) cue.route.draw(g, matrix, camera.position(), marker, now, revised);
            if (marker.x == 0) RouteTrail.edge(g, clip, marker.direction);
            bracket(g, marker);
            double distance = Math.hypot(delta.x, delta.z);
            info = marker.direction + " " + (distance < 100 ? Math.round(distance * 10)/10.0 + "" :
                                             Long.toString(Math.round(distance))) + "m";
        }

        // Lower-left placement leaves the voice panel, hotbar and hearts clear.
        g.fill(x+1, y+1, x+width+1, y+30, 0x79061119);
        g.fill(x, y, x+width, y+29, 0xEB101E27);
        g.fill(x, y, x+2, y+29, revised ? 0xFFFFBF6C : MINT);
        if (cue.route != null && now-started < 520_000_000L) {
            // Briefly trace the top edge as fresh floor data arrives.
            int head = (int)((now-started)*(width+22)/520_000_000L);
            g.fill(x+Math.max(0,head-22), y, x+Math.min(width,head), y+1,
                   revised ? 0xFFFFBF6C : 0xC072F4C4);
        }
        int right = x + width - 6, offset = mc.font.width(info);
        String stage = fit(mc.font, cue.stage.toUpperCase(Locale.ROOT), width - 17 - offset);
        g.text(mc.font, stage, x+7, y+4, BLUE, false);
        if (!info.isEmpty()) g.text(mc.font, info, right-offset, y+4, MINT, false);
        String title = revised ? "New route - " + cue.title : cue.title;
        g.text(mc.font, fit(mc.font, title, width-13), x+7, y+16, revised ? 0xFFFFBF6C : 0xFFF3F7FC, false);
        if (cue.total > 0) {
            for (int i = 0; i < cue.total; i++) {
                int left = x+3 + i*(width-3)/cue.total;
                int end = x+2 + (i+1)*(width-3)/cue.total;
                g.fill(left, y+27, end, y+29, i+1 < cue.step ? MINT : i+1 == cue.step ? BLUE : 0xFF3C5565);
            }
        }
    }
}
