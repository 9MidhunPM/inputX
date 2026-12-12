package inputx;

import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.data.registries.VanillaRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.entity.EntityEquipment;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/** Use the installed game's real menus and recipes, without opening a world. */
public final class WorkbenchTest {
    private static void check(boolean value) {
        if (!value) throw new AssertionError();
    }

    private static void recipe(List<Slot> supplies, List<Slot> grid, String request) throws Exception {
        var batch = Workbench.plan(supplies,request);
        check(batch != null);
        var remaining = new HashMap<>(Workbench.inventory(supplies));
        String jsonPath = "/data/minecraft/recipe/" + batch.output() + ".json";
        try (var file = WorkbenchTest.class.getResourceAsStream(jsonPath);
             var reader = new InputStreamReader(file, StandardCharsets.UTF_8)) {
            var data = JsonParser.parseReader(reader).getAsJsonObject();
            var result = data.getAsJsonObject("result");
            check(result.get("id").getAsString().equals("minecraft:" + batch.output()));
            check(batch.count() == (result.has("count") ? result.get("count").getAsInt() : 1));
            for (int i = 0; i < 9; i++) {
                String ingredient = "";
                if (data.has("pattern")) {
                    var pattern = data.getAsJsonArray("pattern");
                    String row = i/3 < pattern.size() ? pattern.get(i/3).getAsString() : "";
                    if (i%3 < row.length() && row.charAt(i%3) != ' ')
                        ingredient = data.getAsJsonObject("key").get(row.substring(i%3,i%3+1)).getAsString();
                } else if (i==0) ingredient = data.getAsJsonArray("ingredients").get(0).getAsString();
                String name = batch.names()[i];
                if (ingredient.isEmpty()) {
                    check(name == null);
                    grid.get(i).set(ItemStack.EMPTY);
                    continue;
                }
                check(switch (ingredient) {
                    case "#minecraft:wooden_tool_materials", "#minecraft:planks" -> name.endsWith("_planks");
                    case "#minecraft:stone_tool_materials" -> name.equals("cobblestone");
                    case "#minecraft:oak_logs" -> name.equals("oak_log");
                    default -> ingredient.equals("minecraft:" + name);
                });
                remaining.compute(name,(k,n) -> n == 1 ? null : n-1);
                grid.get(i).set(batch.sources()[i].getItem().copyWithCount(1));
            }
        }
        check(batch.matches(grid));
        grid.get(0).set(ItemStack.EMPTY);
        check(!batch.matches(grid));
        check(batch.remaining().equals(remaining));
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        for (var components : BuiltInRegistries.DATA_COMPONENT_INITIALIZERS.build(VanillaRegistries.createWorldLookup()))
            components.apply();
        Inventory inv = new Inventory(null, new EntityEquipment());
        var menu = new CraftingMenu(42, inv);
        var supplies = menu.slots.stream().filter(s -> s.container == inv).toList();
        check(supplies.size() == 36 && menu.getInputGridSlots().size() == 9);
        inv.setItem(0, new ItemStack(Items.OAK_LOG,1));
        inv.setItem(2, new ItemStack(Items.OAK_PLANKS,2));
        inv.setItem(12, new ItemStack(Items.COBBLESTONE,4));
        inv.setItem(35, new ItemStack(Items.STICK,2));
        check(Workbench.plan(supplies,"wooden_axe") == null);
        check(Workbench.plan(supplies,"unknown") == null);
        var named = new ItemStack(Items.BIRCH_PLANKS,8);
        named.set(DataComponents.CUSTOM_NAME, Component.literal("Do not use"));
        inv.setItem(14,named);
        check(Workbench.plan(supplies,"wooden_pickaxe") == null);
        inv.setItem(8,new ItemStack(Items.SPRUCE_PLANKS,1));
        for (String product : List.of("planks","stick","stone_pickaxe","stone_axe","wooden_pickaxe","wooden_axe"))
            recipe(supplies,menu.getInputGridSlots(),product);
        check(inv.getItem(14).getCount() == 8);
        var grid = menu.getInputGridSlots().subList(0,4);
        String[] expected = {"acacia_planks", "acacia_planks", "acacia_planks", "acacia_planks"};
        ItemStack result = new ItemStack(Items.CRAFTING_TABLE);
        for (var slot : grid) slot.set(ItemStack.EMPTY);
        for (var slot : grid) {
            check(!Craft.ready(grid, expected, result, "crafting_table", 1));
            slot.set(new ItemStack(Items.ACACIA_PLANKS));
        }
        check(Craft.ready(grid, expected, result, "crafting_table", 1));
        check(!Craft.ready(grid, expected, ItemStack.EMPTY, "crafting_table", 1));
        grid.get(2).set(new ItemStack(Items.ACACIA_PLANKS,2));
        check(!Craft.ready(grid, expected, result, "crafting_table", 1));
        grid.get(2).set(new ItemStack(Items.OAK_PLANKS));
        check(!Craft.ready(grid, expected, result, "crafting_table", 1));
        System.out.println("InputX workbench checks passed");
    }
}
