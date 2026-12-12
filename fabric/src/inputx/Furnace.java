package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.FurnaceScreen;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.FurnaceMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** One small batch in the player's open, empty vanilla furnace. No background clicks. */
final class Furnace {
    private Furnace() {}

    record Move(Slot source, int destination, String id) {}
    record Batch(int count, String fuel, int units, List<Move> moves, Map<String,Integer> remaining) {}

    private static final class Pending {
        final FurnaceMenu menu;
        final Batch batch;
        final Vec3 start;
        final float health;
        final long started = System.nanoTime();
        long changed = started, last = started;
        int completed, polls, taken, fuel;
        float progress;
        boolean heated;

        Pending(Minecraft mc, FurnaceMenu menu, Batch batch) {
            this.menu = menu;
            this.batch = batch;
            start = mc.player.position();
            health = mc.player.getHealth();
            fuel = batch.units;
        }
    }

    private static Pending turn;
    static boolean pending() { return turn != null; }
    static void reset() { turn = null; }

    static boolean active(Minecraft mc) {
        return mc.player != null && mc.player.gameMode() == GameType.SURVIVAL
                && mc.gui.overlay() == null && mc.gui.screen() instanceof FurnaceScreen screen
                && mc.player.containerMenu instanceof FurnaceMenu menu && screen.getMenu() == menu
                && menu.stillValid(mc.player) && menu.slots.size() == 39;
    }

    static boolean stable(Minecraft mc) {
        return active(mc) && mc.player.onGround() && !mc.player.isPassenger() && mc.player.hurtTime == 0
                && !mc.player.isOnFire() && !mc.player.isInWater() && !mc.player.isInLava()
                && (turn == null || turn.menu == mc.player.containerMenu && mc.player.getHealth() >= turn.health
                        && mc.player.position().distanceToSqr(turn.start) <= .01);
    }

    static boolean empty(Minecraft mc) {
        var menu = (FurnaceMenu)mc.player.containerMenu;
        return !menu.isLit() && menu.getBurnProgress() == 0 && menu.getCarried().isEmpty()
                && menu.slots.subList(0,3).stream().noneMatch(Slot::hasItem);
    }

    static JsonObject visible(Minecraft mc) {
        JsonObject out = Observe.read(mc,"state");
        var view = new Visible(mc,out);
        var origin = mc.player.blockPosition();
        double reach = Math.min(6, mc.player.blockInteractionRange());
        int r = (int)Math.ceil(reach) + 2;
        List<BlockPos> found = new ArrayList<>();
        for (var p : BlockPos.betweenClosed(origin.offset(-r,-r,-r), origin.offset(r,r,r))) {
            if (!mc.level.isInWorldBounds(p) || !mc.level.getWorldBorder().isWithinBounds(p)
                    || !mc.level.getChunkSource().hasChunk(p.getX() >> 4, p.getZ() >> 4)) continue;
            var state = mc.level.getBlockState(p);
            if (!state.is(Blocks.FURNACE) || state.getValue(BlockStateProperties.LIT)) continue;
            var hit = mc.level.clip(new ClipContext(view.eye, Vec3.atCenterOf(p), ClipContext.Block.OUTLINE,
                    ClipContext.Fluid.ANY, view.context));
            if (hit.getType() == HitResult.Type.BLOCK && !hit.isInside() && !hit.isWorldBorderHit()
                    && hit.getBlockPos().equals(p) && view.eye.distanceToSqr(hit.getLocation()) <= reach * reach
                    && !view.obstructed(hit.getLocation())) found.add(p.immutable());
        }
        found.sort(Comparator.comparingDouble(p -> view.eye.distanceToSqr(Vec3.atCenterOf(p))));
        JsonArray rows = new JsonArray();
        for (BlockPos p : found) {
            JsonObject row = new JsonObject();
            row.addProperty("x", p.getX());
            row.addProperty("y", p.getY());
            row.addProperty("z", p.getZ());
            row.addProperty("aimX", p.getX()+.5);
            row.addProperty("aim", p.getY()+.5);
            row.addProperty("aimZ", p.getZ()+.5);
            rows.add(row);
        }
        out.add("furnaces",rows);
        return out;
    }

    private static String ordinary(ItemStack stack) {
        if (stack.isEmpty() || !stack.getComponentsPatch().isEmpty()) return "";
        var key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key.getNamespace().equals("minecraft") ? key.getPath() : "";
    }

    static Batch plan(List<Slot> supplies, int count) {
        if (count < 1 || count > 3 || supplies.size() != 36 || supplies.stream().allMatch(Slot::hasItem))
            return null;
        Map<String,Integer> plain = new HashMap<>();
        for (Slot slot : supplies) plain.merge(ordinary(slot.getItem()),slot.getItem().getCount(),Integer::sum);
        if (plain.getOrDefault("raw_iron",0) < count) return null;
        int units = 1;
        String fuel = plain.containsKey("coal") ? "coal" : plain.containsKey("charcoal") ? "charcoal" : null;
        if (fuel == null) {
            units = (count*2+2)/3;
            for (Slot slot : supplies) {
                String id = ordinary(slot.getItem());
                if (id.endsWith("_planks") && slot.getItem().has(DataComponents.COOKING_FUEL)
                        && plain.get(id) >= units) { fuel = id; break; }
            }
        }
        if (fuel == null) return null;
        List<Move> moves = new ArrayList<>();
        var remaining = Workbench.inventory(supplies);
        for (String id : List.of("raw_iron", fuel)) {
            int needed = id.equals(fuel) ? units : count;
            for (Slot source : supplies) {
                if (!ordinary(source.getItem()).equals(id)) continue;
                int n = Math.min(needed, source.getItem().getCount());
                for (int i = 0; i < n; i++) moves.add(new Move(source, id.equals(fuel) ? 1 : 0, id));
                remaining.compute(id,(key,total) -> total == n ? null : total-n);
                needed -= n;
                if (needed == 0) break;
            }
        }
        return new Batch(count, fuel, units, moves, remaining);
    }

    private static void click(Minecraft mc, FurnaceMenu menu, Slot slot, int button, ContainerInput action) {
        mc.gameMode.handleContainerInput(menu.containerId, slot.index, button, action, mc.player);
    }

    private static boolean fill(Minecraft mc, FurnaceMenu menu, Batch batch) {
        // Check every source and destination before moving anything. Each
        // single right click and return of leftovers finishes in this tick.
        for (Move move : batch.moves) {
            if (!move.source.mayPickup(mc.player) || !menu.getSlot(move.destination).mayPlace(move.source.getItem()))
                return false;
        }
        for (Move move : batch.moves) {
            Slot source = move.source, dest = menu.getSlot(move.destination);
            int before = dest.getItem().getCount();
            if (!menu.getCarried().isEmpty() || !move.id.equals(ordinary(source.getItem()))) return false;
            try {
                click(mc, menu, source, 0, ContainerInput.PICKUP);
                if (!move.id.equals(ordinary(menu.getCarried()))) return false;
                click(mc, menu, dest, 1, ContainerInput.PICKUP);
                if (!move.id.equals(ordinary(dest.getItem())) || dest.getItem().getCount() != before+1)
                    return false;
            } finally {
                if (!menu.getCarried().isEmpty() && !source.hasItem())
                    click(mc, menu, source, 0, ContainerInput.PICKUP);
            }
            if (!menu.getCarried().isEmpty()) return false;
        }
        return true;
    }

    static boolean matches(Batch batch, ItemStack input, ItemStack fuel, ItemStack output) {
        return (input.isEmpty() || ordinary(input).equals("raw_iron"))
                && (fuel.isEmpty() || ordinary(fuel).equals(batch.fuel))
                && (output.isEmpty() || ordinary(output).equals("iron_ingot"))
                && input.getCount()+output.getCount() == batch.count && fuel.getCount() <= batch.units;
    }

    private static JsonObject reply(String status, String reason) {
        JsonObject out = new JsonObject();
        out.addProperty("smelt",status);
        out.addProperty("reason",reason);
        out.addProperty("product","iron_ingot");
        out.addProperty("count",turn == null ? 0 : turn.batch.count);
        out.addProperty("completed",turn == null ? 0 : turn.completed);
        out.addProperty("progress",turn == null ? 0 : turn.progress);
        if (!status.equals("waiting")) reset();
        return out;
    }

    static JsonObject step(Minecraft mc, int count, boolean begin) {
        if (!stable(mc)) return reply("failed","Stand still at an ordinary furnace in Survival");
        var menu = (FurnaceMenu)mc.player.containerMenu;
        var slots = menu.slots.stream().filter(s -> s.container == mc.player.getInventory()).toList();
        if (!menu.getCarried().isEmpty() || slots.size() != 36) return reply("failed","Clear the cursor");
        if (begin) {
            if (turn != null || !empty(mc)) return reply("failed","Use a cold, empty furnace");
            Batch batch = plan(slots,count);
            if (batch == null) return reply("failed","Check raw iron, fuel and free inventory space");
            turn = new Pending(mc,menu,batch);
            if (!fill(mc,menu,batch) || !Workbench.inventory(slots).equals(batch.remaining))
                return reply("failed","Check the ingredients in the furnace");
            return reply("waiting","");
        }
        long now = System.nanoTime();
        if (turn == null || turn.menu != menu || turn.batch.count != count || now-turn.last > 750_000_000L
                || now-turn.started > 45_000_000_000L || now-turn.changed > 4_000_000_000L)
            return reply("failed","Smelting interrupted. Check the furnace");
        turn.last = now;
        turn.polls++;
        var batch = turn.batch;
        Slot result = menu.getResultSlot();
        if (turn.taken != 0) {
            if (turn.polls-turn.taken < 2) return reply("waiting","");
            var expected = new HashMap<>(batch.remaining);
            expected.merge("iron_ingot",count,Integer::sum);
            if (menu.slots.subList(0,3).stream().anyMatch(Slot::hasItem)
                    || !Workbench.inventory(slots).equals(expected))
                return reply("failed","Couldn't verify the iron in inventory");
            return reply("done","");
        }
        var input = menu.getSlot(0).getItem();
        var fuel = menu.getSlot(1).getItem();
        var output = result.getItem();
        if (!matches(batch,input,fuel,output) || output.getCount() < turn.completed
                || output.getCount() > turn.completed+1
                || fuel.getCount() > turn.fuel || !Workbench.inventory(slots).equals(batch.remaining))
            return reply("failed","The furnace or inventory changed");
        if (menu.isLit() && menu.getBurnProgress() > 0) turn.heated = true;
        float progress = (output.getCount() + menu.getBurnProgress()) / count;
        if (progress > turn.progress) turn.changed = now;
        turn.progress = Math.max(turn.progress, Math.min(1, progress));
        turn.completed = output.getCount();
        turn.fuel = fuel.getCount();
        if (turn.completed != count) return reply("waiting","");
        if (!turn.heated || !fuel.isEmpty() || !result.mayPickup(mc.player) || mc.player.getInventory().getFreeSlot() < 0)
            return reply("failed","Check output and inventory space");
        turn.taken = turn.polls;
        click(mc,menu,result,0,ContainerInput.QUICK_MOVE);
        return reply("waiting","");
    }
}
