package inputx;

import java.nio.file.Files;

public final class FullbrightTest {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Fullbright test failed");
    }

    public static void main(String[] args) throws Exception {
        var dir = Files.createTempDirectory("inputx-light");
        var setting = dir.resolve("inputx-fullbright.txt");
        try {
            check(!Fullbright.read(setting));
            check(Fullbright.write(setting, true) && Fullbright.read(setting));
            check(Fullbright.write(setting, false) && !Fullbright.read(setting));
            Files.writeString(setting, "unknown");
            check(!Fullbright.read(setting));
            check(Fullbright.applies(true, false, 1, true));
            check(!Fullbright.applies(true, false, 1, false));
            check(!Fullbright.applies(true, true, 1, true));
            check(!Fullbright.applies(false, false, 1, true));
            check(!Fullbright.applies(true, false, 2, true));
            check(!Fullbright.applies(true, false, 0, true));
        } finally {
            Files.deleteIfExists(setting);
            Files.delete(dir);
        }
        System.out.println("InputX fullbright checks passed");
    }
}
