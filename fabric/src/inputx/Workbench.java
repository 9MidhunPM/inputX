package inputx;

import com.google.gson.JsonObject;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.inventory.CraftingScreen;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

/** One checked batch in an already open vanilla crafting table. */
public final class Workbench {
    private Workbench() {}

    private static final class Pending {
        final CraftingMenu menu;
        final Batch batch;
        final long started = System.nanoTime();
        int polls, taken;

        Pending(CraftingMenu menu, Batch batch) {
            this.menu = menu;
            this.batch = batch;
        }
    }

    private static Pending pending;

    public static void reset() { pending = null; }

    public static boolean active(Minecraft mc) {
        return mc.player != null && mc.gui.overlay() == null
                && mc.gui.screen() instanceof CraftingScreen screen
                && mc.player.containerMenu instanceof CraftingMenu menu
                && screen.getMenu() == menu && menu.stillValid(mc.player)
                && menu.getInputGridSlots().size() == 9;
    }

    private static String name(ItemStack stack) {
        var key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key.getNamespace().equals("minecraft") ? key.getPath() : key.toString();
    }

    private static boolean ordinary(ItemStack item, String kind) {
        if (item.isEmpty() || !item.getComponentsPatch().isEmpty()) return false;
        String id = name(item);
        if (id.contains(":")) return false;
        return switch (kind) {
            case "log" -> id.endsWith("_log") && !id.startsWith("stripped_");
            case "plank" -> id.endsWith("_planks");
            default -> kind.equals(id);
        };
    }

    static Map<String,Integer> inventory(List<Slot> supplies) {
        Map<String,Integer> counts = new HashMap<>();
        for (var slot : supplies) {
            if (slot.hasItem()) counts.merge(name(slot.getItem()), slot.getItem().getCount(), Integer::sum);
        }
        return counts;
    }

    /** Reserve each ingredient once, even when several cells use the same source stack. */
    record Batch(String request, String output, int count, Slot[] sources, String[] names,
                 Map<String,Integer> remaining) {
        boolean matches(List<Slot> grid) {
            for (int i = 0; i < names.length; i++) {
                ItemStack item = grid.get(i).getItem();
                if (names[i] == null ? !item.isEmpty() : item.getCount() != 1 || !ordinary(item, names[i]))
                    return false;
            }
            return true;
        }
    }

    static Batch plan(List<Slot> supplies, String request) {
        String pattern = switch (request) {
            case "planks" -> "L        ";
            case "stick" -> "P  P     ";
            case "furnace" -> "CCCC CCCC";
            case "wooden_pickaxe" -> "PPP S  S ";
            case "stone_pickaxe" -> "CCC S  S ";
            case "iron_pickaxe" -> "III S  S ";
            case "wooden_axe" -> "PP PS  S ";
            case "stone_axe" -> "CC CS  S ";
            default -> "";
        };
        if (pattern.isEmpty()) return null;
        var remaining = inventory(supplies);
        var sources = new Slot[9];
        var names = new String[9];
        for (int i = 0; i < 9; i++) {
            if (pattern.charAt(i) == ' ') continue;
            String kind = switch (pattern.charAt(i)) {
                case 'L' -> "log";
                case 'P' -> "plank";
                case 'C' -> "cobblestone";
                case 'I' -> "iron_ingot";
                case 'S' -> "stick";
                default -> throw new IllegalStateException("Invalid recipe");
            };
            for (var slot : supplies) {
                ItemStack item = slot.getItem();
                if (!ordinary(item, kind)) continue;
                int reserved = 0;
                for (var source : sources) if (source == slot) reserved++;
                if (reserved >= item.getCount()) continue;
                sources[i] = slot;
                names[i] = name(item);
                remaining.compute(names[i], (id,n) -> n == 1 ? null : n-1);
                break;
            }
            if (sources[i] == null) return null;
        }
        String output = request.equals("planks") ? names[0].substring(0, names[0].length()-4)+"_planks" : request;
        int count = request.equals("planks") || request.equals("stick") ? 4 : 1;
        return new Batch(request, output, count, sources, names, remaining);
    }

    private static void click(Minecraft mc, CraftingMenu menu, Slot slot, int button, ContainerInput action) {
        mc.gameMode.handleContainerInput(menu.containerId, slot.index, button, action, mc.player);
    }

    private static boolean fill(Minecraft mc, CraftingMenu menu, List<Slot> supplies, Batch batch) {
        List<Slot> grid = menu.getInputGridSlots();
        // Complete each pickup, single-item placements and return of the remainder
        // in one client tick. No key or cursor stack stays held between polls.
        for (var source : supplies) {
            try {
                for (int i = 0; i < grid.size(); i++) {
                    if (batch.sources[i] != source) continue;
                    Slot cell = grid.get(i);
                    if (cell.hasItem()) return false;
                    if (menu.getCarried().isEmpty()) {
                        if (!source.mayPickup(mc.player) || !ordinary(source.getItem(),batch.names[i])) return false;
                        click(mc,menu,source,0,ContainerInput.PICKUP);
                    }
                    if (!ordinary(menu.getCarried(),batch.names[i]) || !cell.mayPlace(menu.getCarried()))
                        return false;
                    click(mc,menu,cell,1,ContainerInput.PICKUP);
                    if (cell.getItem().getCount() != 1 || !ordinary(cell.getItem(),batch.names[i])) return false;
                }
            } finally {
                if (!menu.getCarried().isEmpty() && !source.hasItem())
                    click(mc,menu,source,0,ContainerInput.PICKUP);
            }
            if (!menu.getCarried().isEmpty()) return false;
        }
        return batch.matches(grid) && inventory(supplies).equals(batch.remaining);
    }

    private static JsonObject reply(String status, String reason) {
        JsonObject result = new JsonObject();
        result.addProperty("craft",status);
        result.addProperty("reason",reason);
        result.addProperty("product",pending == null ? "" : pending.batch.output);
        result.addProperty("count",pending == null ? 0 : pending.batch.count);
        if (!status.equals("waiting")) reset();
        return result;
    }

    /** LocalView has checked the world, single-player conditions and fresh observation token. */
    public static JsonObject step(Minecraft mc, String product, boolean begin) {
        if (!active(mc)) return reply("failed","Open the crafting table first");
        var menu = (CraftingMenu)mc.player.containerMenu;
        var grid = menu.getInputGridSlots();
        var result = menu.getResultSlot();
        var inventory = mc.player.getInventory();
        var supplies = menu.slots.stream().filter(s -> s.container == inventory).toList();
        if (supplies.size() != 36 || !menu.getCarried().isEmpty())
            return reply("failed","Check your inventory and clear the cursor");
        boolean empty = !result.hasItem() && grid.stream().noneMatch(Slot::hasItem);
        if (begin) {
            if (pending != null || !empty) return reply("failed","Clear the crafting table first");
            if (inventory.getFreeSlot() < 0) return reply("failed","Free an inventory slot for the result");
            if (mc.player.getDoLimitedCrafting()) return reply("failed","Table crafting requires unrestricted recipes");
            Batch batch = plan(supplies,product);
            if (batch == null) return reply("failed","Missing ordinary ingredients for this recipe");
            pending = new Pending(menu,batch);
            if (!fill(mc,menu,supplies,batch)) return reply("failed","Check the crafting table grid");
            return reply("waiting","");
        }
        var turn = pending;
        if (turn == null || turn.menu != menu || !turn.batch.request.equals(product)
                || System.nanoTime()-turn.started > 2_000_000_000L || ++turn.polls > 14)
            return reply("failed","Crafting expired. Check the table");
        Batch batch = turn.batch;
        if (turn.taken != 0) {
            if (turn.polls-turn.taken < 2) return reply("waiting","");
            var expected = new HashMap<>(batch.remaining);
            expected.merge(batch.output,batch.count,Integer::sum);
            if (!empty || !expected.equals(inventory(supplies)))
                return reply("failed","I couldn't verify the result. Check your inventory");
            return reply("done","");
        }
        if (!batch.matches(grid) || !inventory(supplies).equals(batch.remaining) || inventory.getFreeSlot() < 0)
            return reply("failed","The ingredients changed. Check the table");
        // Intermediate recipes can appear while slot updates arrive. Never
        // accept anything except the precise final result of the reserved grid.
        if (!ordinary(result.getItem(),batch.output) || result.getItem().getCount() != batch.count)
            return reply("waiting","");
        if (!result.mayPickup(mc.player)) return reply("failed","Unable to collect the result");
        turn.taken = turn.polls;
        click(mc,menu,result,0,ContainerInput.QUICK_MOVE);
        return reply("waiting","");
    }
}
