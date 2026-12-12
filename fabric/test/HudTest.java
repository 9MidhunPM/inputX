package inputx;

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
