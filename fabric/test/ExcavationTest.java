package inputx;

import java.util.HashMap;
import java.util.Map;
import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/** Headless safety checks using vanilla blocks. */
public class ExcavationTest implements BlockGetter {
    private final Map<BlockPos,BlockState> states = new HashMap<>();
    public BlockState getBlockState(BlockPos pos) {
        return states.getOrDefault(pos, Blocks.AIR.defaultBlockState());
    }
    public BlockEntity getBlockEntity(BlockPos pos) { return null; }
    public FluidState getFluidState(BlockPos pos) { return getBlockState(pos).getFluidState(); }
    public int getHeight() { return 384; }
    public int getMinY() { return -64; }

    private void expect(int cut, boolean entry) {
        if (Excavation.next(this, BlockPos.ZERO) != cut || Excavation.entry(this, BlockPos.ZERO) != entry)
            throw new AssertionError(states.toString());
    }
    private void staircase() {
        states.clear();
        for (int z=-1; z<=17; z++) {
            for (int y=-10; y<0; y++)
                states.put(new BlockPos(0,y,z), (y>=-3 ? Blocks.DIRT : Blocks.STONE).defaultBlockState());
        }
        for (int depth=0; depth<8; depth++) {
            BlockPos start = new BlockPos(0,-depth,2*depth);
            for (int distance : List.of(1,2)) {
                BlockPos feet = start.south(distance);
                for (int cut=Excavation.next(this,feet); cut!=3; cut=Excavation.next(this,feet)) {
                    if (cut == -2) throw new AssertionError("invalid landing");
                    BlockPos at = feet.above(cut);
                    for (double offset : List.of(-.12,0.,.12)) {
                        Vec3 eye = Vec3.upFromBottomCenterOf(start,1.62).add(0,0,offset);
                        Vec3 target = Vec3.upFromBottomCenterOf(at, cut==2 ? .7 : .5);
                        var hit = clip(new ClipContext(eye,target,ClipContext.Block.OUTLINE,
                                ClipContext.Fluid.ANY,CollisionContext.empty()));
                        if (hit.getType()!=HitResult.Type.BLOCK || !hit.getBlockPos().equals(at)
                                || eye.distanceTo(hit.getLocation()) > 4.5)
                            throw new AssertionError("aim missed " + at);
                    }
                    states.remove(at);
                }
            }
            for (int i=-1; i<=2; i++) {
                var tile = Terrain.column(this,start.south(i),List.of());
                if (tile==null || tile.height()!=-depth-(i>0 ? 1 : 0)
                        || tile.ceiling() < -depth+2.08)
                    throw new AssertionError("return jump at " + start + " " + tile);
            }
        }
    }

    private void run() {
        BlockPos base = BlockPos.ZERO;
        expect(-2, false);
        states.put(base.below(2), Blocks.STONE.defaultBlockState());
        expect(3, false);
        states.put(base.below(), Blocks.GRASS_BLOCK.defaultBlockState());
        expect(-1, true);
        states.put(base, Blocks.SHORT_GRASS.defaultBlockState());
        expect(0, true);
        states.put(base, Blocks.DIRT.defaultBlockState());
        expect(0, false);
        states.put(base.above(), Blocks.GRASS_BLOCK.defaultBlockState());
        states.put(base.above(2), Blocks.LEAF_LITTER.defaultBlockState());
        expect(1, false);
        states.put(base.above(2), Blocks.WHEAT.defaultBlockState());
        expect(-2, false);
        states.remove(base.above(2));
        states.put(base.above(), Blocks.STONE.defaultBlockState());
        expect(1, false);
        states.put(base.above(2), Blocks.STONE.defaultBlockState());
        expect(2, false);
        for (Block hazard : List.of(Blocks.LAVA,Blocks.WATER,Blocks.MAGMA_BLOCK,Blocks.CHEST,
                Blocks.GRAVEL,Blocks.SAND,Blocks.POWDER_SNOW,Blocks.TNT,Blocks.TORCH)) {
            for (BlockPos pos : List.of(base.east(), base.above(3), base.below(2))) {
                BlockState original = states.put(pos,hazard.defaultBlockState());
                expect(-2, false);
                if (original == null) states.remove(pos); else states.put(pos,original);
            }
        }
        for (Block keep : List.of(Blocks.GLASS,Blocks.OAK_LOG,Blocks.OAK_PLANKS,Blocks.DIAMOND_ORE,
                Blocks.CRAFTING_TABLE,Blocks.REDSTONE_BLOCK,Blocks.COBBLESTONE)) {
            states.put(base,keep.defaultBlockState());
            expect(-2,false);
        }
        staircase();
        System.out.println("InputX excavation checks passed");
    }
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        new ExcavationTest().run();
    }
}
