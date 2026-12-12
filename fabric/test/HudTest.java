package inputx;

import java.util.List;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector4f;

/** Cue parser and camera projection checks against the game classpath. */
public final class HudTest {
    private static int checks;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("HUD check " + (checks+1));
        checks++;
    }

    public static void main(String[] args) {
        Hud.Cue plan = Hud.parse("2/3_Jumping_up Tree -26.000 65.500 32.125");
        check(plan.stage().equals("2/3 Jumping up"));
        check(plan.step() == 2 && plan.total() == 3);
        check(plan.goal().x == -26 && plan.goal().y == 65.5 && plan.goal().z == 32.125);
        Hud.Cue cue = Hud.parse("Crafting Making_sticks_-_1/2");
        check(cue.title().equals("Making sticks - 1/2") && cue.goal() == null);
        check(cue.step() == 0 && cue.total() == 0);
        check(cue.route() == null && plan.route() == null);
        // Same fixture as tests/test_hud.py. The destination is beyond
        // the observed route and should stay fixed as the map moves.
        String prefix = "Walking Tree 0.500 65.500 22.500 ";
        Hud.Cue turn = Hud.parse(prefix+"____6AAABAAAAAAIEAAAEBAI");
        check(turn.goal().equals(new Vec3(.5,65.5,22.5)));
        check(turn.route().points().equals(List.of(new Vec3(-1.5,64,.5),
            new Vec3(.5,64,.5), new Vec3(.5,65,1.5))));
        RouteTrail detour = Hud.parse(prefix+"____6AAABAAAAAAIAAAo").route();
        check(detour.divertedFrom(turn.route()));
        check(!turn.route().divertedFrom(turn.route()));
        RouteTrail next = new RouteTrail(List.of(new Vec3(.42,64,.5),new Vec3(.5,65,1.5)));
        check(!next.divertedFrom(turn.route()));
        RouteTrail farther = new RouteTrail(List.of(new Vec3(-1.5,64,4.5),new Vec3(-1.5,64,11.5)));
        check(!farther.divertedFrom(detour));
        RouteTrail shallow = new RouteTrail(List.of(new Vec3(-1.5,64,.5),new Vec3(-.5,64,10.5)));
        check(shallow.divertedFrom(detour));
        String door = "Walking Door 0.500 65.350 8.500 ";
        RouteTrail straight = Hud.parse(door+"AAAACAAABAAAAAAIAAAw").route();
        RouteTrail bypass = Hud.parse(door+"AAAACAAABAAAAAAS-AAT-AAr").route();
        check(bypass.divertedFrom(straight));
        check(!Hud.parse(door+"____-AAABAAAAAA4AAAY").route().divertedFrom(bypass));
        for (String bad : new String[] {"", "=", "____6AAABAAAAAAIAAAo+", "A".repeat(16),
                "A".repeat(52), "____6AAABAAAAAAIAH8o", "f___6AAABAAAAAAIAAAo"})
            check(Hud.parse(prefix+bad) == null);
        for (String bad : new String[] {null, "-", "Missing", "Extra fields here", "4/3_Walk Tree",
                "X Name\n", "Ab|c Name", "A B 15.111 -99999999.999 2.333", "A B NaN 1.222 2.333",
                "A B 3.14 2.232 1.456", "A " + "B".repeat(65), "A".repeat(27) + " B"}) {
            check(Hud.parse(bad) == null);
        }
        check(Hud.fresh(5_000_000_000L, 50_000_000L));
        check(!Hud.fresh(12_000_000_000L, 50_000_000L));
        check(!Hud.fresh(3_000_000_000L, 1_800_000_000L));
        check(!Hud.fresh(-1, 0));
        check(Hud.project(new Vector4f(0f,0f,0f,1f), 400, 300).equals(new Hud.Marker(200, 150, "Ahead")));
        check(Hud.project(new Vector4f(-1f,1f,0f,2f), 400, 300).equals(new Hud.Marker(100, 75, "Left")));
        check(Hud.project(new Vector4f(1f,-1f,0f,2f), 400, 300).equals(new Hud.Marker(300, 225, "Right")));
        check(Hud.project(new Vector4f(-1f,1f,0f,-1f), 400, 300).equals(new Hud.Marker(0, 0, "Behind")));
        check(Hud.project(new Vector4f(0f,-1f,0f,1f), 400, 300).equals(new Hud.Marker(0, 0, "Below")));
        check(Hud.project(new Vector4f(0f,2f,0f,1f), 400, 300).equals(new Hud.Marker(0, 0, "Above")));
        check(Hud.project(new Vector4f(1f,0f,0f,1f), 400, 300).equals(new Hud.Marker(0, 0, "Right")));
        System.out.println("InputX HUD checks passed: " + checks);
    }
}
