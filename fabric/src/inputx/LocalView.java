package inputx;

import com.google.gson.JsonObject;
import java.io.IOException;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.ByteBuffer;
import java.nio.channels.ServerSocketChannel;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.gui.screens.inventory.CreativeModeInventoryScreen;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.inventory.ContainerInput;

/** Non-blocking local IPC. All world reads happen on the client tick thread. */
public final class LocalView {
    private static ServerSocketChannel server;
    private static SocketChannel client;
    private static final ByteBuffer request = ByteBuffer.allocate(96);
    private static boolean failed;
    private static int idle;
    private static long world, tick;
    private static Object level;
    private static final long PID = ProcessHandle.current().pid();

    private static void start() throws IOException {
        Path dir = Path.of(System.getenv("XDG_RUNTIME_DIR"), "inputx-" + PID);
        Files.createDirectory(dir, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        Path path = dir.resolve("view");
        server = ServerSocketChannel.open(StandardProtocolFamily.UNIX);
        server.configureBlocking(false);
        server.bind(UnixDomainSocketAddress.of(path));
        dir.toFile().deleteOnExit();
        path.toFile().deleteOnExit();
        System.out.println("[InputX] Local companion ready, protocol 2");
    }

    private static boolean privateWorld(Minecraft mc) {
        var host = mc.getSingleplayerServer();
        return host != null && !host.isPublished() && host.getPlayerCount() == 1
            && mc.hasSingleplayerServer() && mc.level != null && mc.player != null
            && mc.player.isAlive() && !mc.player.isSpectator() && mc.gameMode != null
            && mc.isWindowActive() && !mc.isPaused();
    }

    static boolean available(Minecraft mc) {
        return privateWorld(mc) && mc.gui.screen() == null
            && mc.gui.overlay() == null && mc.mouseHandler.isMouseGrabbed()
            && mc.options.getCameraType().isFirstPerson();
    }

    // This is the vanilla inventory number-key action. Only an existing sapling
    // can move and only to an empty hotbar slot. No creation or item drops.
    private static boolean prepare(Minecraft mc, String query) {
        String[] fields = query.split(" ");
        if (fields.length != 5) return false;
        long requested = Long.parseLong(fields[2]);
        int src = Integer.parseInt(fields[3]), dest = Integer.parseInt(fields[4]);
        var p = mc.player;
        if (Long.parseLong(fields[1]) != world || requested > tick || tick-requested > 4
                || src < 9 || src > 35 || dest < 0 || dest > 8 || p.containerMenu != p.inventoryMenu
                || !p.inventoryMenu.getCarried().isEmpty() || !p.getInventory().getItem(dest).isEmpty()) return false;
        var item = BuiltInRegistries.ITEM.getKey(p.getInventory().getItem(src).getItem());
        if (!item.getNamespace().equals("minecraft") || !item.getPath().endsWith("_sapling")) return false;
        mc.gameMode.handleContainerInput(p.inventoryMenu.containerId, src, dest, ContainerInput.SWAP, p);
        return true;
    }

    public static void frame(Minecraft mc) {
        if (level == mc.level) Camera.frame(mc);
        else Camera.active = false;
    }

    public static boolean mining(Minecraft mc) {
        return Dig.target != null && System.nanoTime()-Dig.last < 95000000L
            && level == mc.level && available(mc);
    }

    private static boolean fresh(String[] a) {
        if (a.length < 3 || Long.parseLong(a[1]) != world) return false;
        long requested = Long.parseLong(a[2]);
        return requested < tick && tick-requested <= 3;
    }

    private static JsonObject answer(Minecraft mc, String query) {
        JsonObject out = new JsonObject();
        String[] a = query.split(" ");
        boolean ok = available(mc);
        if (query.equals("inventory")) {
            ok = privateWorld(mc) && (mc.gui.screen() instanceof InventoryScreen
                                  || mc.gui.screen() instanceof CreativeModeInventoryScreen);
        } else if (ok) {
            switch (a[0]) {
                case "state", "trees", "near", "plot" -> out = Observe.read(mc, query);
                case "terrain" -> out = Terrain.read(mc, a);
                case "ground" -> out = Terrain.ground(mc);
                case "landmarks" -> out = Landmarks.read(mc);
                case "block" -> {
                    out = Observe.read(mc, "state");
                    BlockView.add(mc,out);
                }
                case "inspect" -> out.addProperty("id",BlockView.inspect(mc,
                    Integer.parseInt(a[1]),Integer.parseInt(a[2]),Integer.parseInt(a[3])));
                case "sapling" -> ok = fresh(a) && prepare(mc,query);
                case "aim", "pan" -> {
                    ok = fresh(a);
                    if (ok && a[0].equals("aim"))
                        ok = Camera.begin(mc,Double.parseDouble(a[3]),Double.parseDouble(a[4]));
                    else if (ok) Camera.renew();
                    out.addProperty("turning",Camera.active);
                    out.addProperty("yaw",mc.player.getYRot());
                    out.addProperty("pitch",mc.player.getXRot());
                }
                case "dig", "mine" -> ok = fresh(a) && Dig.step(mc, new BlockPos(
                        Integer.parseInt(a[3]), Integer.parseInt(a[4]), Integer.parseInt(a[5])),
                        a[6], a[0].equals("dig"),out);
                case "craft", "check" -> {
                    ok = fresh(a);
                    if (ok) out = Craft.step(mc,a[3],a[0].equals("craft"));
                }
                default -> ok = false;
            }
        }
        if (!ok || !a[0].equals("craft") && !a[0].equals("check")) Craft.reset();
        if (!ok || !a[0].equals("mine") && !a[0].equals("dig")) Dig.stop(mc);
        if (!ok || !a[0].equals("pan") && !a[0].equals("aim")) Camera.active = false;
        out.addProperty("ok", ok);
        out.addProperty("world", world);
        out.addProperty("tick", tick);
        out.addProperty("pid", PID);
        out.addProperty("protocol", 2);
        out.addProperty("terrainVersion", 1);
        return out;
    }

    public static void tick(Minecraft mc) {
        if (failed) return;
        try {
            if (server == null) start();
            if (mc.level != level) { level = mc.level; world++; Craft.reset(); Dig.stop(mc); Camera.active = false; }
            tick++;
            if (!mining(mc)) Dig.stop(mc);
            if (client == null) {
                client = server.accept();
                if (client == null) return;
                client.configureBlocking(false);
                idle = 0;
                request.clear();
            }
            int count = client.read(request);
            if (count < 0 || ++idle > 20 || !request.hasRemaining()) { drop(); return; }
            if (count == 0 || request.get(request.position()-1) != 10) { Dig.stop(mc); return; }
            String query = new String(request.array(), 0, request.position()-1, StandardCharsets.US_ASCII);
            String line = answer(mc, query).toString() + "\n";
            ByteBuffer reply = StandardCharsets.UTF_8.encode(line);
            client.write(reply);
            if (reply.hasRemaining()) drop();
            request.clear();
            idle = 0;
        } catch (IOException | RuntimeException e) {
            if (server == null || !server.isOpen() || client == null) failed = true;
            System.err.println("[InputX] Local view unavailable: " + e.getClass().getSimpleName());
            drop();
        }
    }

    private static void drop() {
        Craft.reset();
        Camera.active = false;
        Dig.stop(Minecraft.getInstance());
        if (client != null) {
            try { client.close(); } catch (IOException ignored) {}
            client = null;
        }
    }
}
