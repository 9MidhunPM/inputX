package inputx;

import com.google.gson.JsonObject;
import java.util.HashMap;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;

/** No client, server, save, display or network. Only vanilla registries and a flat test floor. */
public final class SignalTest implements BlockGetter {
    private final Map<BlockPos, BlockState> blocks = new HashMap<>();
    private int unloadedZ = 10;

    public BlockState getBlockState(BlockPos pos) {
        if (pos.getZ() >= unloadedZ) throw new AssertionError("Read beyond loaded cells");
        return blocks.getOrDefault(pos, (pos.getY() < 0 ? Blocks.STONE : Blocks.AIR).defaultBlockState());
    }
    public BlockEntity getBlockEntity(BlockPos pos) { return null; }
    public FluidState getFluidState(BlockPos pos) { return getBlockState(pos).getFluidState(); }
    public int getHeight() { return 384; }
    public int getMinY() { return -64; }

    private void check(double z, float yaw, String kind, String id, double distance) {
        JsonObject result = Signals.probe(this, new Vec3(.5,.5,z), yaw, at -> at.getZ() < unloadedZ);
        if (!kind.equals(result.get("kind").getAsString()) || !id.equals(result.get("id").getAsString())
                || distance != result.get("distance").getAsDouble())
            throw new AssertionError("Expected " + kind + " " + id + " at " + distance + ", got " + result);
    }

    private void run() {
        check(.5f, 0, "clear", "stone", 3);
        BlockPos floor = new BlockPos(0,-1,2);
        blocks.put(floor, Blocks.AIR.defaultBlockState());
        check(.5f, 0, "drop", "air", 1.5);
        for (int level : new int[]{0, 4, 8}) { // source, flowing, falling
            blocks.put(floor, Blocks.LAVA.defaultBlockState().setValue(LiquidBlock.LEVEL, level));
            check(.5f, 0, "lava", "lava", 1.5);
            blocks.put(floor, Blocks.WATER.defaultBlockState().setValue(LiquidBlock.LEVEL, level));
            check(.5f, 0, "water", "water", 1.5);
        }
        blocks.put(floor, Blocks.MAGMA_BLOCK.defaultBlockState());
        check(.5f, 0, "hazard", "magma_block", 1.5);
        blocks.put(floor.above(), Blocks.STONE.defaultBlockState());
        check(.5f, 0, "step", "stone", 1.5);
        blocks.put(floor.above(2), Blocks.DIRT.defaultBlockState());
        check(.5f, 0, "blocked", "dirt", 1.5);
        blocks.put(new BlockPos(0,0,1), Blocks.WATER.defaultBlockState());
        check(.5f, 0, "water", "water", .5);
        check(.5f, 180, "clear", "stone", 3);
        check(1, 180, "clear", "stone", 3);
        check(2, 180, "water", "water", 0);
        blocks.clear();
        unloadedZ = 2;
        check(.5f, 0, "unknown", "air", 1.5);
        check(-1, 0, "clear", "stone", 3);
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        new SignalTest().run();
        System.out.println("InputX terrain signal checks passed");
    }
}
