package inputx;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.LinkOption;
import java.nio.file.StandardOpenOption;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.LightmapRenderStateExtractor;
import net.minecraft.client.renderer.state.LightmapRenderState;

/** Opt-in client lighting. Only the local lightmap changes, never world light. */
public final class Fullbright {
    private static Boolean enabled;

    private Fullbright() {}

    private static Path setting(Minecraft mc) {
        return mc.gameDirectory.toPath().resolve("config/inputx-fullbright.txt");
    }

    static boolean read(Path file) {
        try {
            return Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS) && Files.size(file) <= 8
                    && Files.readString(file).strip().equals("on");
        } catch (IOException e) {
            return false;
        }
    }

    static boolean write(Path file, boolean on) {
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(file, on ? "on\n" : "off\n", StandardOpenOption.CREATE,
                    StandardOpenOption.WRITE, StandardOpenOption.TRUNCATE_EXISTING, LinkOption.NOFOLLOW_LINKS);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    static boolean set(Minecraft mc, boolean on) {
        if (!write(setting(mc), on)) return false;
        enabled = on;
        return true;
    }

    static boolean applies(boolean integrated, boolean published, int players, boolean on) {
        return integrated && !published && players == 1 && on;
    }

    public static void apply(Minecraft mc, LightmapRenderState state) {
        if (!state.needsUpdate || mc.level == null || mc.player == null) return;
        var host = mc.getSingleplayerServer();
        if (host == null) return;
        if (enabled == null) enabled = read(setting(mc));
        if (applies(mc.hasSingleplayerServer(), host.isPublished(), host.getPlayerCount(), enabled)) {
            state.ambientColor = LightmapRenderStateExtractor.WHITE;
        }
    }
}
