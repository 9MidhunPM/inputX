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
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.gui.screens.inventory.CreativeModeInventoryScreen;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.level.storage.LevelResource;

/** Non-blocking local IPC. All world reads happen on the client tick thread. */
public final class LocalView {
    private static ServerSocketChannel server;
    private static SocketChannel client;
    private static final ByteBuffer request = ByteBuffer.allocate(256);
    private static final Set<String> EQUIPMENT = Set.of("crafting_table","furnace","wooden_pickaxe","stone_pickaxe",
        "iron_pickaxe","diamond_pickaxe","netherite_pickaxe","copper_pickaxe","golden_pickaxe",
        "wooden_axe","stone_axe","iron_axe","diamond_axe","netherite_axe","copper_axe","golden_axe");
    private static String save;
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

    private static String saveKey(Minecraft mc) {
        if (save != null) return save;
        try {
            Path root = mc.getSingleplayerServer().getWorldPath(LevelResource.ROOT).toRealPath();
            var attrs = Files.readAttributes(root,BasicFileAttributes.class);
            String identity = root + "\n" + attrs.creationTime() + "\n" + attrs.fileKey();
            save = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(identity.getBytes(StandardCharsets.UTF_8)));
            return save;
        } catch (IOException | java.security.NoSuchAlgorithmException e) {
            return "";
        }
    }

    // Vanilla inventory number-key action. A tool may displace a verified
    // common stack into the source slot if the hotbar filled up while digging.
    private static boolean prepare(Minecraft mc, String query) {
        String[] fields = query.split(" ");
        boolean tool = fields[0].equals("equip");
        boolean swap = tool && fields.length == 7;
        if (!swap && fields.length != (tool ? 6 : 5)) return false;
        long requested = Long.parseLong(fields[2]);
        int src = Integer.parseInt(fields[3]), dest = Integer.parseInt(fields[4]);
        var p = mc.player;
        if (Long.parseLong(fields[1]) != world || requested > tick || tick-requested > 4
                || src < 9 || src > 35 || dest < 0 || dest > 8 || p.containerMenu != p.inventoryMenu
                || !p.inventoryMenu.getCarried().isEmpty()) return false;
        var previous = p.getInventory().getItem(dest);
        if (swap) {
            if (!Set.of("leaf_litter", "dirt", "cobblestone").contains(fields[6])
                    || !BuiltInRegistries.ITEM.getKey(previous.getItem()).toString().equals("minecraft:"+fields[6])
                    || previous.has(net.minecraft.core.component.DataComponents.CUSTOM_NAME)) return false;
        } else if (!previous.isEmpty()) return false;
        var item = BuiltInRegistries.ITEM.getKey(p.getInventory().getItem(src).getItem());
        if (!item.getNamespace().equals("minecraft")) return false;
        if (tool ? !EQUIPMENT.contains(fields[5]) || !fields[5].equals(item.getPath())
                 : !item.getPath().endsWith("_sapling")) return false;
        mc.gameMode.handleContainerInput(p.inventoryMenu.containerId, src, dest, ContainerInput.SWAP, p);
        return true;
    }

    public static void frame(Minecraft mc) {
        if (level == mc.level) Camera.frame(mc);
        else Camera.active = false;
    }

    public static boolean mining(Minecraft mc) {
        return Dig.target != null && System.nanoTime()-Dig.last < 130000000L
            && level == mc.level && available(mc);
    }

    private static boolean fresh(String[] a) {
        if (a.length < 3 || Long.parseLong(a[1]) != world) return false;
        long requested = Long.parseLong(a[2]);
        return requested < tick && tick-requested <= 3;
    }

    private static JsonObject answer(Minecraft mc, String query) {
        JsonObject out = new JsonObject();
        int separator = query.indexOf('|');
        String hud = separator < 0 ? null : query.substring(separator+1);
        if (separator >= 0) query = query.substring(0, separator);
        String[] a = query.split(" ");
        boolean ok = available(mc);
        if (query.equals("inventory")) {
            ok = privateWorld(mc) && (mc.gui.screen() instanceof InventoryScreen
                                  || mc.gui.screen() instanceof CreativeModeInventoryScreen);
        } else if (query.equals("furnace")) {
            ok = privateWorld(mc);
            boolean active = ok && Furnace.active(mc);
            if (active) out = Observe.read(mc,"state");
            out.addProperty("furnace",active);
            out.addProperty("empty",active && Furnace.empty(mc));
        } else if (a[0].equals("smelt") || a[0].equals("smeltcheck") || a[0].equals("closefurnace")) {
            boolean close = a[0].equals("closefurnace");
            ok = privateWorld(mc) && Furnace.active(mc) && fresh(a) && a.length == (close ? 3 : 4);
            if (ok && close) {
                ok = mc.player.containerMenu.getCarried().isEmpty();
                if (ok) mc.player.closeContainer();
            } else if (ok) out = Furnace.step(mc, Integer.parseInt(a[3]), a[0].equals("smelt"));
        } else if (query.equals("table")) {
            ok = privateWorld(mc);
            boolean active = ok && Workbench.active(mc);
            if (active) out = Observe.read(mc,"state");
            out.addProperty("table",active);
        } else if (a[0].equals("bench") || a[0].equals("benchcheck") || a[0].equals("closetable")) {
            ok = privateWorld(mc) && Workbench.active(mc) && fresh(a);
            if (ok && a[0].equals("closetable")) {
                ok = mc.player.containerMenu.getCarried().isEmpty();
                if (ok) mc.player.closeContainer();
            } else if (ok) out = Workbench.step(mc,a[3],a[0].equals("bench"));
        } else if (ok) {
            switch (a[0]) {
                case "state", "trees", "near", "plot", "drops", "tables" -> out = Observe.read(mc, query);
                case "terrain" -> {
                    out = Terrain.read(mc, a);
                    Observe.drops(mc,out);
                }
                case "animal" -> out = Animal.read(mc,tick);
                case "livestock" -> out = Animal.visible(mc,tick);
                case "trackanimal" -> {
                    ok = a.length == 5 && fresh(a);
                    if (ok) out = Animal.lock(mc,tick,Long.parseLong(a[2]),
                            Integer.parseInt(a[3]),Integer.parseInt(a[4]));
                }
                case "interactanimal" -> {
                    ok = fresh(a);
                    if (ok) out = Animal.interact(mc,Integer.parseInt(a[3]));
                }
                case "quarry" -> out = Excavation.read(mc);
                case "fullbright" -> {
                    ok = a.length == 4 && fresh(a) && (a[3].equals("on") || a[3].equals("off"));
                    if (ok) {
                        boolean on = a[3].equals("on");
                        if (Fullbright.set(mc, on)) out.addProperty("fullbright", on);
                    }
                }
                case "furnaces" -> out = Furnace.visible(mc);
                case "ores" -> out = Ore.read(mc);
                case "ground" -> out = Terrain.ground(mc);
                case "pointed" -> out = Terrain.pointed(mc);
                case "landmarks" -> out = Landmarks.read(mc);
                case "block" -> {
                    out = Observe.read(mc, "state");
                    Ore.tools(mc.player.getInventory(), out);
                    BlockView.add(mc,out);
                }
                case "inspect" -> out.addProperty("id",BlockView.inspect(mc,
                    Integer.parseInt(a[1]),Integer.parseInt(a[2]),Integer.parseInt(a[3])));
                case "sapling","equip" -> ok = fresh(a) && prepare(mc,query);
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
            if (a[0].equals("animal") || a[0].equals("livestock") || a[0].equals("terrain"))
                Animal.track(mc,out,tick);
        }
        if (!ok || !a[0].equals("smelt") && !a[0].equals("smeltcheck")) Furnace.reset();
        if (!ok || !a[0].equals("bench") && !a[0].equals("benchcheck")) Workbench.reset();
        if (!ok || !a[0].equals("craft") && !a[0].equals("check")) Craft.reset();
        if (!ok || !a[0].equals("mine") && !a[0].equals("dig")) Dig.stop(mc);
        if (!ok || !a[0].equals("pan") && !a[0].equals("aim")) Camera.active = false;
        if (!ok) Hud.clear();
        else {
            if (hud != null) Hud.update(mc,hud);
            else if (!query.equals("near") && !query.equals("table")) Hud.pulse();
            if (out.has("signals")) out.addProperty("save",saveKey(mc));
        }
        out.addProperty("ok", ok);
        out.addProperty("world", world);
        out.addProperty("tick", tick);
        out.addProperty("pid", PID);
        out.addProperty("protocol", 2);
        out.addProperty("terrainVersion", 1);
        out.addProperty("miningVersion", 1);
        out.addProperty("furnaceVersion", 1);
        out.addProperty("fullbrightVersion", 1);
        out.addProperty("survivalVersion", 1);
        out.addProperty("livestockVersion", 1);
        out.addProperty("animalTrackingVersion", 1);
        out.addProperty("hudRouteVersion", 1);
        return out;
    }

    public static void tick(Minecraft mc) {
        if (failed) return;
        try {
            if (server == null) start();
            if (mc.level != level) {
                level = mc.level;
                world++;
                Terrain.tree.clear();
                Animal.reset();
                save = null;
                Hud.clear();
                Furnace.reset();
                Workbench.reset();
                Craft.reset();
                Dig.stop(mc);
                Camera.active = false;
            }
            tick++;
            if (Furnace.pending() && (!privateWorld(mc) || !Furnace.stable(mc))) Furnace.reset();
            if (!mining(mc)) Dig.stop(mc);
            if (client == null) {
                client = server.accept();
                if (client == null) return;
                client.configureBlocking(false);
                idle = 0;
                request.clear();
            }
            if (!available(mc)) {
                Terrain.tree.clear();
                Animal.reset();
            } else Animal.pin.expire(tick);
            int count = client.read(request);
            if (count < 0 || ++idle > 20 || !request.hasRemaining()) { drop(); return; }
            // Catch-up ticks can run back-to-back before the client has
            // scheduled its next request. Do not advance a dig on an empty
            // tick. The independent age and focus checks above still stop it.
            if (count == 0 || request.get(request.position()-1) != 10) return;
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
        Terrain.tree.clear();
        Animal.reset();
        Hud.clear();
        Furnace.reset();
        Workbench.reset();
        Craft.reset();
        Camera.active = false;
        Dig.stop(Minecraft.getInstance());
        if (client != null) {
            try { client.close(); } catch (IOException ignored) {}
            client = null;
        }
    }
}
