package inputx;

import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.data.registries.VanillaRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/** In-memory inventory fixtures using the installed game's item components. */
public final class FurnaceTest {
    private static int checks;
    private static void check(boolean valid) {
        if (!valid) throw new AssertionError("Furnace check " + (checks+1));
        checks++;
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        for (var c : BuiltInRegistries.DATA_COMPONENT_INITIALIZERS.build(VanillaRegistries.createWorldLookup()))
            c.apply();
        try (var file = FurnaceTest.class.getResourceAsStream("/data/minecraft/recipe/iron_ingot_from_smelting_raw_iron.json");
             var reader = new InputStreamReader(file, StandardCharsets.UTF_8)) {
            var data = JsonParser.parseReader(reader).getAsJsonObject();
            check(data.get("cookingtime").getAsInt() == 200);
            check(data.get("ingredient").getAsString().equals("minecraft:raw_iron"));
            check(data.getAsJsonObject("result").get("id").getAsString().equals("minecraft:iron_ingot"));
        }
        var inv = new SimpleContainer(36);
        List<Slot> slots = new ArrayList<>();
        for (int i = 0; i < 36; i++) slots.add(new Slot(inv,i,0,0,Slot.Section.INVENTORY));
        inv.setItem(0,new ItemStack(Items.RAW_IRON,2));
        inv.setItem(1,new ItemStack(Items.CRIMSON_PLANKS,4));
        check(Furnace.plan(slots,1) == null);
        inv.setItem(2,new ItemStack(Items.OAK_PLANKS,1));
        inv.setItem(3,new ItemStack(Items.BIRCH_PLANKS,1));
        check(Furnace.plan(slots,1).units() == 1);
        check(Furnace.plan(slots,2) == null);
        inv.setItem(4,new ItemStack(Items.OAK_PLANKS,1));
        check(Furnace.plan(slots,2).units() == 2);
        check(Furnace.plan(slots,3) == null);
        inv.setItem(35,new ItemStack(Items.RAW_IRON,2));
        var plan = Furnace.plan(slots,3);
        check(plan.fuel().equals("oak_planks") && plan.units()==2 && plan.moves().size()==5);
        check(plan.remaining().get("raw_iron")==1 && !plan.remaining().containsKey("oak_planks"));
        check(plan.moves().get(2).source() == slots.get(35) && plan.moves().get(4).source() == slots.get(4));
        check(inv.getItem(0).getCount()==2 && inv.getItem(4).getCount()==1);
        check(Furnace.plan(slots,0)==null && Furnace.plan(slots,4)==null);
        inv.setItem(5,new ItemStack(Items.CHARCOAL,2));
        check(Furnace.plan(slots,3).fuel().equals("charcoal"));
        inv.setItem(6,new ItemStack(Items.COAL,2));
        var coal = Furnace.plan(slots,3);
        check(coal.fuel().equals("coal") && coal.units()==1 && coal.remaining().get("coal")==1);
        var empty = ItemStack.EMPTY;
        var raw = new ItemStack(Items.RAW_IRON,3);
        var fuel = new ItemStack(Items.COAL,1);
        var ingots = new ItemStack(Items.IRON_INGOT,3);
        check(Furnace.matches(coal,raw,fuel,empty));
        check(Furnace.matches(coal,raw.copyWithCount(1),empty,ingots.copyWithCount(2)));
        check(Furnace.matches(coal,empty,empty,ingots));
        check(!Furnace.matches(coal,empty,empty,ingots.copyWithCount(2)));
        check(!Furnace.matches(coal,raw,new ItemStack(Items.CHARCOAL),empty));
        check(!Furnace.matches(coal,raw,fuel.copyWithCount(2),empty));
        check(!Furnace.matches(coal,empty,empty,new ItemStack(Items.GOLD_INGOT,3)));
        inv.getItem(6).set(DataComponents.CUSTOM_NAME,Component.literal("Keep this"));
        check(Furnace.plan(slots,3).fuel().equals("charcoal"));
        inv.getItem(35).set(DataComponents.CUSTOM_NAME,Component.literal("Keep this"));
        check(Furnace.plan(slots,3)==null);
        for (int i=7; i<35; i++) inv.setItem(i,new ItemStack(Items.DIRT));
        check(Furnace.plan(slots,1)==null);
        System.out.println("InputX furnace checks passed (" + checks + ")");
    }
}
