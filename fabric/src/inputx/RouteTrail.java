package inputx;

import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Vector4f;

/** Display-only copy of the currently observed A* segments. Never used to steer. */
record RouteTrail(List<Vec3> points) {
    static RouteTrail decode(String token) {
        // Three signed ints in sixteenths, followed by up to eight XYZ
        // offsets in eighths (horizontal) and sixteenths (vertical).
        if (token.length() < 20 || token.length() > 48 || token.length()%4 != 0
                || !token.matches("[a-zA-Z0-9_-]+")) return null;
        var data = ByteBuffer.wrap(Base64.getUrlDecoder().decode(token));
        Vec3 anchor = new Vec3(data.getInt()/16., data.getInt()/16., data.getInt()/16.);
        if (Math.max(Math.abs(anchor.x),Math.abs(anchor.z)) > 30_000_000
                || Math.abs(anchor.y) > 30_000_000) return null;
        var points = new ArrayList<Vec3>();
        points.add(anchor);
        while (data.hasRemaining()) {
            Vec3 next = anchor.add(data.get()/8., data.get()/16., data.get()/8.);
            Vec3 last = points.getLast();
            if (Math.abs(next.y-last.y) > 1.25 || next.distanceTo(last) > 16.25) return null;
            points.add(next);
        }
        return new RouteTrail(List.copyOf(points));
    }

    boolean divertedFrom(RouteTrail old) {
        // Settling within half a block of the next waypoint is normal.
        // Extending a straight stretch on a new map is normal too.
        Vec3 start = points.getFirst();
        int next = start.distanceTo(old.points.get(1)) <= .55 ? 2 : 1;
        if (next >= old.points.size()) return false;
        Vec3 expected = old.points.get(next).subtract(start);
        Vec3 actual = points.get(1).subtract(start);
        double length = Math.min(expected.length(), actual.length());
        if (length < .2) return false;
        // Even a shallow detour can avoid a full blocked column on long
        // stretches. Compare the bearings over their shared distance.
        return expected.normalize().distanceTo(actual.normalize()) * length > .4;
    }

    static Vector4f clip(Matrix4f matrix, Vec3 delta) {
        return matrix.transform(new Vector4f((float)delta.x, (float)delta.y, (float)delta.z, 1f));
    }

    void draw(GuiGraphicsExtractor g, Matrix4f matrix, Vec3 eye, Hud.Marker target,
              long now, boolean revised) {
        int w = g.guiWidth(), h = g.guiHeight();
        double pulse = Math.sin(now / 270_000_000.);
        int glow = (int)(52 + pulse * 14) << 24;
        int drawn = 0;
        // Interpolate along each planned segment independently. Never join
        // corners or draw a shortcut from the last known point to the goal.
        for (int i = 1; i < points.size() && drawn < 20; i++) {
            Vec3 a = points.get(i-1), b = points.get(i);
            int divisions = Math.max(1, (int)Math.ceil(a.distanceTo(b)/.85));
            boolean vertical = Math.abs(a.y-b.y) > .15;
            int color = revised ? 0xFFBF6C : vertical ? 0x9AD4FF : 0x72F4C4;
            for (int j = 1; j <= divisions && drawn < 20; j++) {
                Vec3 point = a.lerp(b, (double)j/divisions).add(0, .13, 0);
                Hud.Marker marker = Hud.project(clip(matrix, point.subtract(eye)), w, h);
                int x = marker.x(), y = marker.y();
                if (x == 0 || x < Math.min(186,w/2) && y >= h-96
                        || Math.abs(x-w/2) < 8 && Math.abs(y-h/2) < 8
                        || Math.abs(x-target.x()) < 12 && Math.abs(y-target.y()) < 12) continue;
                int size = j == divisions ? 2 : 1;
                g.fill(x-size-2, y-size-2, x+size+3, y+size+3, glow | color);
                g.fill(x-size-1, y-size-1, x+size+2, y+size+2, 0xA60B1922);
                g.fill(x-size, y-size, x+size+1, y+size+1, 0xDF000000 | color);
                if (size == 2) g.fill(x-1, y-1, x+2, y+2, 0xFFF3FCFF);
                drawn++;
            }
        }
    }

    /** A high-contrast edge chevron points back toward an off-screen target. */
    static void edge(GuiGraphicsExtractor g, Vector4f clip, String direction) {
        int w = g.guiWidth(), h = g.guiHeight();
        int dx = switch (direction) {
            case "Left" -> -1;
            case "Right" -> 1;
            case "Behind" -> clip.x < 0 ? -1 : 1;
            default -> 0;
        };
        int dy = direction.equals("Above") ? -1 : direction.equals("Below") ? 1 : 0;
        if (dx == 0 && dy == 0) return;
        int x = dx == 0 ? w/2 : dx < 0 ? 12 : w-12;
        int y = dy == 0 ? h/2 : dy < 0 ? 18 : h-62;
        // A chevron, not just a color signal. Keep the hotbar clear.
        for (int border = 2; border >= 1; border--) {
            for (int i=-4; i<=4; i++) {
                int px = x + dx*(2-Math.abs(i)) + dy*i;
                int py = y + dy*(2-Math.abs(i)) + dx*i;
                g.fill(px-border, py-border, px+border+1, py+border+1,
                       border == 2 ? 0xDF0A1420 : 0xFF72F4C4);
            }
        }
    }
}
