package inputx;

import com.google.gson.JsonObject;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.entity.player.StackedItemContents;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.InventoryMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.display.RecipeDisplayId;
import net.minecraft.world.item.crafting.display.ShapedCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapelessCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;

/** One ordinary 2x2 recipe per request, invoked only on guarded client ticks. */
public final class Craft {
    private Craft() {}

    private static final class Plan {
        final String request;
        final String[] grid = new String[4];
        final int[] sources = new int[4];
        final Map<String,Integer> expected;
        final int menuIdentity;
        final long started = System.nanoTime();
        String output;
        int count, polls, taken;

        Plan(String request, InventoryMenu menu) {
            this.request = output = request;
            count = request.equals("crafting_table") ? 1 : 4;
            expected = inventory(menu);
            menuIdentity = System.identityHashCode(menu);
        }

        boolean ingredient(InventoryMenu menu, int cell, String type) {
            for (int i = InventoryMenu.INV_SLOT_START; i < InventoryMenu.USE_ROW_SLOT_END; i++) {
                ItemStack stack = menu.getSlot(i).getItem();
                if (stack.isEmpty() || !stack.getComponentsPatch().isEmpty()) continue;
                String name = id(stack);
                if (!matches(name, type)) continue;
                int reserved = 0;
                for (int from : sources) if (from == i) reserved++;
                if (reserved >= stack.getCount()) continue;
                sources[cell] = i;
                grid[cell] = name;
                expected.compute(name, (k,n) -> n == 1 ? null : n - 1);
                return true;
            }
            return false;
        }

        boolean prepare(InventoryMenu menu) {
            return switch (request) {
                case "planks" -> {
                    if (!ingredient(menu, 0, "log")) yield false;
                    output = grid[0].substring(0, grid[0].length()-4) + "_planks";
                    yield true;
                }
                case "crafting_table" -> ingredient(menu, 0, "plank") && ingredient(menu, 1, "plank")
                        && ingredient(menu, 2, "plank") && ingredient(menu, 3, "plank");
                case "stick" -> ingredient(menu, 0, "plank") && ingredient(menu, 2, "plank");
                case "torch" -> ingredient(menu, 0, "fuel") && ingredient(menu, 2, "stick");
                default -> false;
            };
        }
    }

    private static Plan pending;

    /** Forget a cancelled turn. Never click after cancellation. */
    public static void reset() { pending = null; }

    private static boolean matches(String name, String type) {
        return switch (type) {
            case "log" -> name.endsWith("_log") && !name.startsWith("stripped_");
            case "plank" -> name.endsWith("_planks");
            case "fuel" -> name.equals("coal") || name.equals("charcoal");
            default -> name.equals(type);
        };
    }

    private static String id(ItemStack stack) {
        var key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key.getNamespace().equals("minecraft") ? key.getPath() : "";
    }

    private static Map<String,Integer> inventory(InventoryMenu menu) {
        Map<String,Integer> totals = new HashMap<>();
        for (int i = InventoryMenu.INV_SLOT_START; i < InventoryMenu.USE_ROW_SLOT_END; i++) {
            ItemStack stack = menu.getSlot(i).getItem();
            if (!stack.isEmpty()) totals.merge(id(stack), stack.getCount(), Integer::sum);
        }
        return totals;
    }

    private static boolean exact(ItemStack stack, String name, int count) {
        if (name == null) return stack.isEmpty();
        return stack.getCount() == count && id(stack).equals(name) && stack.getComponentsPatch().isEmpty();
    }

    // Recipe book results and their four slot updates can arrive on separate
    // client ticks. A partial grid never authorizes a click.
    static boolean ready(List<Slot> slots, String[] grid, ItemStack result, String output, int count) {
        if (slots.size() != 4 || grid.length != 4 || !exact(result, output, count)) return false;
        for (int i = 0; i < 4; i++) {
            if (!exact(slots.get(i).getItem(), grid[i], 1)) return false;
        }
        return true;
    }

    private static RecipeDisplayId book(Minecraft mc, Plan plan) {
        var contents = new StackedItemContents();
        mc.player.getInventory().fillStackedContents(contents);
        var context = SlotDisplayContext.fromLevel(mc.level);
        for (var group : mc.player.getRecipeBook().getCollections()) {
            for (var entry : group.getRecipes()) {
                if (!(entry.display() instanceof ShapedCraftingRecipeDisplay
                        || entry.display() instanceof ShapelessCraftingRecipeDisplay)) continue;
                var results = entry.resultItems(context);
                if (results.size() != 1 || !exact(results.getFirst(), plan.output, plan.count)
                        || !entry.canCraft(contents) || entry.craftingRequirements().isEmpty()) continue;
                var ingredients = entry.craftingRequirements().get();
                int n = 0;
                for (String s : plan.grid) if (s != null) n++;
                if (ingredients.size() != n) continue;
                // Don't let auto-fill substitute a different wood, fuel, named
                // stack, or special item that the player didn't ask to spend.
                var menu = mc.player.inventoryMenu;
                int pos = 0;
                for (int from : plan.sources) {
                    if (from == 0) continue;
                    var required = ingredients.get(pos++);
                    ItemStack chosen = menu.getSlot(from).getItem();
                    if (!required.test(chosen)) return null;
                    for (int i = InventoryMenu.INV_SLOT_START; i < InventoryMenu.USE_ROW_SLOT_END; i++) {
                        ItemStack other = menu.getSlot(i).getItem();
                        if (required.test(other) && !ItemStack.isSameItemSameComponents(chosen, other))
                            return null;
                    }
                }
                return entry.id();
            }
        }
        return null;
    }

    private static void click(Minecraft mc, int slot, int button, ContainerInput input) {
        mc.gameMode.handleContainerInput(InventoryMenu.CONTAINER_ID, slot, button, input, mc.player);
    }

    /** Vanilla left-click pick up, right-click one into each cell, return remainder.
     *  No cursor stack spans a tick, even if the next observation is cancelled. */
    private static boolean fill(Minecraft mc, Plan plan) {
        InventoryMenu menu = mc.player.inventoryMenu;
        for (int from = InventoryMenu.INV_SLOT_START; from < InventoryMenu.USE_ROW_SLOT_END; from++) {
            var source = menu.getSlot(from);
            try {
                for (int cell = 0; cell < plan.sources.length; cell++) {
                    if (plan.sources[cell] != from) continue;
                    var dest = menu.getInputGridSlots().get(cell);
                    if (dest.hasItem()) return false;
                    if (menu.getCarried().isEmpty()) click(mc, from, 0, ContainerInput.PICKUP);
                    if (menu.getCarried().isEmpty() || !id(menu.getCarried()).equals(plan.grid[cell])
                            || !dest.mayPlace(menu.getCarried())) return false;
                    click(mc, dest.index, 1, ContainerInput.PICKUP);
                    if (!exact(dest.getItem(), plan.grid[cell], 1)) return false;
                }
            } finally {
                if (!menu.getCarried().isEmpty() && !source.hasItem())
                    click(mc, from, 0, ContainerInput.PICKUP);
            }
            if (!menu.getCarried().isEmpty()) return false;
        }
        return true;
    }

    private static JsonObject reply(String status, String reason) {
        JsonObject out = new JsonObject();
        out.addProperty("craft", status);
        out.addProperty("reason", reason);
        out.addProperty("product", pending == null ? "" : pending.output);
        out.addProperty("count", pending == null ? 0 : pending.count);
        if (!status.equals("waiting")) reset();
        return out;
    }

    public static JsonObject step(Minecraft mc, String product, boolean start) {
        InventoryMenu menu = mc.player.inventoryMenu;
        if (start) reset();
        if (mc.player.containerMenu != menu || !menu.getCarried().isEmpty()
                || menu.getInputGridSlots().size() != 4 || !menu.stillValid(mc.player))
            return reply("failed", "Close the container and clear the cursor");
        var result = menu.getResultSlot();
        boolean empty = !result.hasItem() && menu.getInputGridSlots().stream().noneMatch(s -> s.hasItem());
        if (start) {
            if (!empty) return reply("failed", "Clear the inventory crafting grid first");
            if (mc.player.getInventory().getFreeSlot() < 0)
                return reply("failed", "Free an inventory slot for the crafted item");
            pending = new Plan(product, menu);
            if (!pending.prepare(menu)) return reply("failed", "Missing ingredients");
            var recipe = book(mc, pending);
            if (recipe != null && !mc.player.isCreative()) {
                mc.gameMode.handlePlaceRecipe(menu.containerId, recipe, false);
            } else {
                if (recipe == null && mc.player.getDoLimitedCrafting())
                    return reply("failed", "This recipe is not unlocked");
                if (!fill(mc, pending)) return reply("failed", "Check the inventory crafting grid");
            }
            return reply("waiting", "");
        }
        Plan plan = pending;
        if (plan == null || !plan.request.equals(product) || plan.menuIdentity != System.identityHashCode(menu)
                || System.nanoTime() - plan.started > 2_000_000_000L || ++plan.polls > 14)
            return reply("failed", "Crafting expired. Check the inventory grid");
        if (plan.taken != 0) {
            if (plan.polls - plan.taken < 2) return reply("waiting", "");
            if (!empty || !inventory(menu).equals(plan.expected))
                return reply("failed", "Could not verify the result. Check your inventory");
            return reply("done", "");
        }
        // Only take the server-confirmed result of the exact one-batch grid.
        // No additional inputs are ever sent to try a failed recipe again.
        if (!ready(menu.getInputGridSlots(), plan.grid, result.getItem(), plan.output, plan.count)
                || !inventory(menu).equals(plan.expected)) {
            // Reserve two polls to verify the inventory after pickup.
            if (plan.polls >= 12) return reply("failed", "The recipe changed. Check the inventory grid");
            return reply("waiting", "");
        }
        if (!result.mayPickup(mc.player) || mc.player.getInventory().getFreeSlot() < 0)
            return reply("failed", "Inventory changed before crafting");
        plan.taken = plan.polls;
        plan.expected.merge(plan.output, plan.count, Integer::sum);
        click(mc, result.index, 0, ContainerInput.QUICK_MOVE);
        return reply("waiting", "");
    }
}
