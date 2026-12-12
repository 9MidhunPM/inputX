package inputx;

import com.google.gson.JsonObject;
import inputx.BlockView.Reason;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagLoader;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/** The same eligibility predicates as the live hit check, using vanilla block shapes. */
public final class BlockViewTest implements BlockGetter {
    private static final AABB PLAYER = new AABB(.2, 0, .2, .8, 1.8, .8);
    private final Map<BlockPos,BlockState> blocks = new HashMap<>();
    private int checks;

    public BlockState getBlockState(BlockPos pos) {
        return blocks.getOrDefault(pos, Blocks.AIR.defaultBlockState());
    }
    public BlockEntity getBlockEntity(BlockPos at) { return null; }
    public FluidState getFluidState(BlockPos at) { return getBlockState(at).getFluidState(); }
    public int getHeight() { return 384; }
    public int getMinY() { return -64; }

    private void expect(Reason expected, Reason actual) {
        if (expected != actual) throw new AssertionError(expected + " vs " + actual + " for " + blocks);
        checks++;
    }

    private Reason breaking(BlockPos at, Block block, AABB player) {
        blocks.put(at, block.defaultBlockState());
        return BlockView.removable(this, at, getBlockState(at), player, player.minY, p -> true, a -> false);
    }

    private void footprint() {
        // Removing a wall at arm's length or in direct contact is allowed.
        BlockPos edge = BlockPos.ZERO.east();
        double distance = new AABB(edge).distanceToSqr(new Vec3(.5, 1.62, .5));
        expect(Reason.OK, BlockView.reach(true, distance, 4.5));
        expect(Reason.OK, breaking(edge, Blocks.STONE, PLAYER.move(.15, 0, 0)));
        expect(Reason.OK, breaking(edge, Blocks.STONE, PLAYER.move(.17, 0, 0)));
        expect(Reason.OK, breaking(edge, Blocks.STONE, PLAYER.move(.2, 0, 0)));
        expect(Reason.FOOTPRINT, breaking(BlockPos.ZERO.below(), Blocks.STONE, PLAYER));
        blocks.put(edge.below(2), Blocks.STONE.defaultBlockState());
        expect(Reason.OK, breaking(edge.below(), Blocks.STONE, PLAYER.move(.2, 0, 0)));
        expect(Reason.FOOTPRINT, breaking(edge.below(), Blocks.STONE, PLAYER.move(.21, 0, 0)));
        expect(Reason.OK, breaking(BlockPos.ZERO.above(2), Blocks.STONE, PLAYER));
        expect(Reason.OK, breaking(BlockPos.ZERO.above(3), Blocks.STONE, PLAYER));
        expect(Reason.OK, breaking(BlockPos.ZERO.above(3), Blocks.OAK_LOG, PLAYER));
        expect(Reason.OK, breaking(BlockPos.ZERO.above(4), Blocks.STONE, PLAYER));
        expect(Reason.OK, BlockView.reach(true, 4.5*4.5, 4.5));
        expect(Reason.OUT_OF_REACH, BlockView.reach(true, 4.5*4.5+.001, 4.5));
        expect(Reason.UNLOADED, BlockView.reach(false, distance, 4.5));
    }

    private void workbench() {
        blocks.clear();
        BlockPos at = BlockPos.ZERO.east();
        BlockState table = Blocks.CRAFTING_TABLE.defaultBlockState();
        expect(Reason.OK, BlockView.targetKind(this, at, table, false));
        expect(Reason.OK, breaking(at, Blocks.CRAFTING_TABLE, PLAYER.move(.2,0,0)));
        expect(Reason.FOOTPRINT, breaking(BlockPos.ZERO.below(), Blocks.CRAFTING_TABLE, PLAYER));
        for (Block container : List.of(Blocks.FURNACE, Blocks.CHEST, Blocks.BARREL, Blocks.HOPPER)) {
            expect(Reason.PROTECTED, BlockView.targetKind(this, at, container.defaultBlockState(), false));
            blocks.put(at.north(), container.defaultBlockState());
            expect(Reason.PROTECTED, breaking(at, Blocks.CRAFTING_TABLE, PLAYER));
        }
        blocks.remove(at.north());
        blocks.put(at.above(), Blocks.GRAVEL.defaultBlockState());
        expect(Reason.FALLING, breaking(at, Blocks.CRAFTING_TABLE, PLAYER));
        blocks.put(at.above(), Blocks.LAVA.defaultBlockState());
        expect(Reason.FLUID, breaking(at, Blocks.CRAFTING_TABLE, PLAYER));
        blocks.put(at.above(), Blocks.TNT.defaultBlockState());
        expect(Reason.HAZARD, breaking(at, Blocks.CRAFTING_TABLE, PLAYER));
        if (Excavation.natural(table)) throw new AssertionError("Auto excavation must preserve tables");
    }

    private void surroundings() {
        blocks.clear();
        BlockPos at = BlockPos.ZERO.south(2);
        expect(Reason.UNBREAKABLE, breaking(at, Blocks.BEDROCK, PLAYER));
        expect(Reason.OK, breaking(at, Blocks.STONE, PLAYER));
        expect(Reason.UNLOADED, BlockView.removable(this, at, getBlockState(at), PLAYER, 0,
                p -> !p.equals(at.north()), a -> false));
        expect(Reason.ENTITY, BlockView.removable(this, at, getBlockState(at), PLAYER, 0,
                p -> true, a -> a.intersects(new AABB(at))));
        for (var pair : Map.of(Blocks.WATER, Reason.FLUID, Blocks.LAVA, Reason.FLUID,
                Blocks.GRAVEL, Reason.FALLING, Blocks.SAND, Reason.FALLING,
                Blocks.CHEST, Reason.PROTECTED, Blocks.TORCH, Reason.ATTACHMENT,
                Blocks.TNT, Reason.HAZARD, Blocks.MAGMA_BLOCK, Reason.HAZARD).entrySet()) {
            blocks.put(at.above(), pair.getKey().defaultBlockState());
            expect(pair.getValue(), breaking(at, Blocks.STONE, PLAYER));
        }
        blocks.clear();
        blocks.put(at.east(), Blocks.GRAVEL.defaultBlockState());
        expect(Reason.HAZARD, breaking(at, Blocks.STONE, PLAYER));
        blocks.put(at.east().below(), Blocks.STONE.defaultBlockState());
        expect(Reason.OK, breaking(at, Blocks.STONE, PLAYER));
        blocks.clear();
        expect(Reason.UNSUPPORTED, breaking(at.below(), Blocks.DIRT, PLAYER));
        blocks.put(at.below(2), Blocks.STONE.defaultBlockState());
        blocks.put(at, Blocks.LEAF_LITTER.defaultBlockState());
        expect(Reason.OK, breaking(at.below(), Blocks.DIRT, PLAYER));
    }

    private void placement() {
        blocks.clear();
        BlockPos at = BlockPos.ZERO.east().below();
        BlockState stone = Blocks.STONE.defaultBlockState();
        blocks.put(at, stone);
        expect(Reason.OK, BlockView.placementBase(this, at, stone));
        expect(Reason.UNSUPPORTED, BlockView.placementBase(this, at, Blocks.OAK_SLAB.defaultBlockState()));
        blocks.put(at.above(), Blocks.WATER.defaultBlockState());
        expect(Reason.FLUID, BlockView.placementBase(this, at, stone));
        blocks.put(at.above(), Blocks.SHORT_GRASS.defaultBlockState());
        expect(Reason.OCCUPIED, BlockView.placementBase(this, at, stone));
        AABB cell = new AABB(at.above());
        expect(Reason.FOOTPRINT, BlockView.placementSpace(cell, PLAYER.move(.3,0,0), a -> true, a -> false));
        expect(Reason.ENTITY, BlockView.placementSpace(cell, PLAYER, a -> true, a -> true));
        expect(Reason.COLLISION, BlockView.placementSpace(cell, PLAYER, a -> false, a -> false));
        expect(Reason.OK, BlockView.placementSpace(cell, PLAYER, a -> true, a -> false));
    }

    private void schema() {
        JsonObject out = new JsonObject();
        for (Reason reason : Reason.values()) {
            BlockView.report(out, reason, Reason.OK);
            if (out.get("safeBreak").getAsBoolean() != (reason == Reason.OK)
                    || !out.get("safePlace").getAsBoolean()
                    || !out.get("breakReason").getAsString().equals(reason.code)
                    || !out.get("placeReason").getAsString().equals("ok")) throw new AssertionError(out);
            BlockView.report(out, Reason.OK, reason);
            if (out.get("safePlace").getAsBoolean() != (reason == Reason.OK)
                    || !out.get("safeBreak").getAsBoolean()
                    || !out.get("placeReason").getAsString().equals(reason.code)) throw new AssertionError(out);
            checks++;
        }
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        var registry = BuiltInRegistries.BLOCK;
        registry.prepareTagReload(new TagLoader.LoadResult<>(registry.key(), Map.of(
                BlockTags.LOGS, List.of(registry.wrapAsHolder(Blocks.OAK_LOG))))).apply();
        var test = new BlockViewTest();
        test.footprint();
        test.workbench();
        test.surroundings();
        test.placement();
        test.schema();
        System.out.println("InputX block safety checks passed (" + test.checks + ")");
    }
}
