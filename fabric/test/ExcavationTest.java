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
    private BlockPos hidden;
    public BlockState getBlockState(BlockPos pos) {
        if (pos.equals(hidden)) throw new AssertionError("Read behind an opaque wall");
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
        // Two blocks of horizontal travel per descent from surface to deep slate.
        int surface = 64, bottom = -55;
        for (int z=-1; z<=2*(surface-bottom)+1; z++) {
            for (int y=bottom-2; y<surface; y++)
                states.put(new BlockPos(0,y,z), (y>=surface-3 ? Blocks.DIRT
                        : y>=0 ? Blocks.STONE : Blocks.DEEPSLATE).defaultBlockState());
        }
        for (int depth=0; depth<surface-bottom; depth++) {
            BlockPos start = new BlockPos(0,surface-depth,2*depth);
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
                if (tile==null || tile.height()!=start.getY()-(i>0 ? 1 : 0)
                        || tile.ceiling() < start.getY()+2.08)
                    throw new AssertionError("return jump at " + start + " " + tile);
            }
        }
    }

    private void tunnel() {
        states.clear();
        BlockPos at = new BlockPos(0,-55,0);
        if (Excavation.tunnel(this,at) != -2) throw new AssertionError("No floor");
        states.put(at.below(), Blocks.DEEPSLATE.defaultBlockState());
        for (Block rock : List.of(Blocks.DEEPSLATE, Blocks.TUFF, Blocks.CALCITE,
                Blocks.DEEPSLATE_DIAMOND_ORE, Blocks.IRON_ORE, Blocks.DEEPSLATE_REDSTONE_ORE)) {
            for (int i=0; i<=2; i++) states.put(at.above(i), rock.defaultBlockState());
            for (int i=2; i>=0; i--) {
                if (Excavation.tunnel(this,at) != i) throw new AssertionError("Wrong tunnel cut for " + rock);
                states.remove(at.above(i));
            }
            if (Excavation.tunnel(this,at) != 3 || !states.containsKey(at.below()))
                throw new AssertionError("Tunnel requires intact floor");
        }
        for (Block hazard : List.of(Blocks.LAVA, Blocks.WATER, Blocks.GRAVEL, Blocks.CHEST, Blocks.TNT)) {
            for (var pos : List.of(at.below(), at.east(), at.above(3))) {
                var old = states.put(pos, hazard.defaultBlockState());
                if (Excavation.tunnel(this,at) != -2) throw new AssertionError("Unsafe tunnel " + hazard);
                if (old == null) states.remove(pos); else states.put(pos,old);
            }
        }
    }

    private void supportedSides() {
        BlockPos cut = BlockPos.ZERO, side = cut.south();
        for (Block falling : List.of(Blocks.GRAVEL, Blocks.SAND, Blocks.RED_SAND)) {
            states.clear();
            for (int y = -2; y <= 2; y++) states.put(cut.above(y), Blocks.STONE.defaultBlockState());
            states.put(side.below(2), Blocks.DEEPSLATE.defaultBlockState());
            for (int y = -1; y <= 2; y++) states.put(side.above(y), falling.defaultBlockState());
            if (Excavation.tunnel(this,cut) != 2 || !Excavation.adjacent(this,cut))
                throw new AssertionError("Stable side stack blocked a tunnel");
            if (Excavation.adjacent(this,cut,side) || Excavation.next(this,side) != -2)
                throw new AssertionError("Stack inside the landing");
            for (int y = 2; y >= -1; y--) {
                if (Excavation.next(this,cut) != y || !Excavation.adjacent(this,cut.above(y),cut.north()))
                    throw new AssertionError("Side stack unsafe after cut " + y);
                states.remove(cut.above(y));
            }
            if (Excavation.next(this,cut) != 3) throw new AssertionError("Blocked completed landing");
            for (Block unsafe : List.of(Blocks.AIR, Blocks.LAVA, Blocks.WATER, Blocks.MAGMA_BLOCK,
                    Blocks.OAK_SLAB, Blocks.POWDER_SNOW, Blocks.TNT)) {
                states.put(side.below(2), unsafe.defaultBlockState());
                if (Excavation.adjacent(this,cut) || Excavation.next(this,cut) != -2)
                    throw new AssertionError("Unsafe base under " + falling);
            }
            states.clear();
            states.put(cut, Blocks.STONE.defaultBlockState());
            states.put(cut.above(), falling.defaultBlockState());
            if (Excavation.adjacent(this,cut)) throw new AssertionError("Overhead " + falling);
        }
    }

    private int diamonds(boolean clear) {
        return Ore.visible(this, new Vec3(.5,1.62,.5), new Vec3(0,0,1), new Vec3(1,0,0),
                new Vec3(0,.7,0), 4.5, CollisionContext.empty(), surface -> clear).size();
    }

    private void visibleOre() {
        BlockPos target = new BlockPos(0,1,4);
        for (Block ore : List.of(Blocks.DIAMOND_ORE, Blocks.DEEPSLATE_DIAMOND_ORE,
                                 Blocks.IRON_ORE, Blocks.DEEPSLATE_IRON_ORE)) {
            states.clear();
            states.put(target, ore.defaultBlockState());
            if (diamonds(true) != 1 || diamonds(false) != 0) throw new AssertionError("Visible or obstructed ore");
            for (Block screen : List.of(Blocks.STONE, Blocks.GLASS, Blocks.LAVA, Blocks.WATER)) {
                states.put(target.north(), screen.defaultBlockState());
                if (screen == Blocks.STONE) hidden = target;
                if (diamonds(true) != 0) throw new AssertionError("Saw through " + screen);
                hidden = null;
            }
            states.clear();
            states.put(target.south(2), ore.defaultBlockState());
            states.put(target.north(6), ore.defaultBlockState());
            if (diamonds(true) != 0) throw new AssertionError("Out-of-reach or behind camera");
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
        // No material signal for a buried ore block. Only the top cut is reported.
        for (Block rock : List.of(Blocks.STONE,Blocks.DIAMOND_ORE,Blocks.DEEPSLATE_DIAMOND_ORE)) {
            states.put(base,rock.defaultBlockState());
            expect(2,false);
        }
        for (Block keep : List.of(Blocks.GLASS,Blocks.OAK_LOG,Blocks.OAK_PLANKS,
                Blocks.CRAFTING_TABLE,Blocks.REDSTONE_BLOCK,Blocks.COBBLESTONE)) {
            states.put(base,keep.defaultBlockState());
            expect(-2,false);
        }
        staircase();
        tunnel();
        supportedSides();
        visibleOre();
        System.out.println("InputX excavation checks passed");
    }
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        new ExcavationTest().run();
    }
}
