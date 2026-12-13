package inputx;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagLoader;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.SegmentableBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.SnowLayerBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.SlabType;
import net.minecraft.world.level.block.state.properties.StairsShape;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/** Vanilla collision shapes and ray casts on in-memory blocks. No client or save. */
public final class TerrainTest implements BlockGetter {
    private final Map<BlockPos, BlockState> blocks = new HashMap<>();
    private final BlockPos target = new BlockPos(0, 0, 4);
    private final Vec3 eye = new Vec3(.5, 1.62, .5);
    private final CollisionContext context = CollisionContext.empty();
    private int checks;

    public BlockState getBlockState(BlockPos pos) {
        return blocks.getOrDefault(pos, Blocks.AIR.defaultBlockState());
    }
    public BlockEntity getBlockEntity(BlockPos pos) { return null; }
    public FluidState getFluidState(BlockPos pos) { return getBlockState(pos).getFluidState(); }
    public int getHeight() { return 384; }
    public int getMinY() { return -64; }

    private void check(boolean ok, String label) {
        if (!ok) throw new AssertionError(label + " for " + blocks);
        checks++;
    }

    private void column(Terrain.Cell expected, AABB... mobs) {
        Terrain.Cell got = Terrain.column(this, BlockPos.ZERO, List.of(mobs));
        check(Objects.equals(got, expected), "Expected " + expected + ", got " + got);
    }

    private void put(int y, Block b) {
        blocks.put(new BlockPos(0, y, 0), b.defaultBlockState());
    }

    private void surfaces() {
        column(null);
        for (int h = -5; h <= 5; h++) {
            blocks.clear();
            for (int y = -6; y < h; y++) put(y, Blocks.STONE);
            column(Math.abs(h) > 4 ? null : new Terrain.Cell('.', h, h+4, null, false));
        }
        blocks.clear();
        put(-1, Blocks.OAK_SLAB);
        column(new Terrain.Cell('.', -.5, 3.5, null, false));
        put(2, Blocks.STONE);
        column(new Terrain.Cell('i', -.5, 2, null, false));
        put(1, Blocks.STONE);
        column(null);
        blocks.clear();
        put(-1, Blocks.DIRT_PATH);
        column(new Terrain.Cell('.', -.0625, 3.9375, null, false));
        put(-1, Blocks.STONE);
        for (Block cover : List.of(Blocks.LEAF_LITTER, Blocks.FERN, Blocks.SHORT_DRY_GRASS)) {
            put(0,cover);
            column(new Terrain.Cell('.', 0, 4, null, false));
        }
        put(0,Blocks.AIR);
        column(null, new AABB(.8, 0, .9, 2, 2, 2));
        column(new Terrain.Cell('.', 0, 2, null, false), new AABB(.8, 2, .9, 2, 3, 2));
        put(0, Blocks.OAK_STAIRS);
        column(new Terrain.Cell('.', 1, 5, Direction.NORTH, false));
        BlockState stair = Blocks.OAK_STAIRS.defaultBlockState();
        blocks.put(BlockPos.ZERO, stair.setValue(StairBlock.SHAPE, StairsShape.INNER_LEFT));
        column(null);
        blocks.put(BlockPos.ZERO, stair.setValue(StairBlock.HALF, Half.TOP));
        column(null);
        BlockState slab = Blocks.OAK_SLAB.defaultBlockState();
        blocks.put(BlockPos.ZERO, slab.setValue(SlabBlock.WATERLOGGED, true));
        column(null);
        for (Block b : List.of(Blocks.OAK_DOOR, Blocks.FIRE, Blocks.WATER, Blocks.LAVA, Blocks.MAGMA_BLOCK,
                Blocks.WITHER_ROSE, Blocks.POWDER_SNOW, Blocks.CACTUS, Blocks.CAMPFIRE, Blocks.CHEST,
                Blocks.GRAVEL, Blocks.SWEET_BERRY_BUSH, Blocks.OAK_FENCE, Blocks.FROSTED_ICE)) {
            // Neither a roof above a hazard nor a floor below it is a valid alternative.
            blocks.clear();
            put(-1, Blocks.STONE);
            put(0, b);
            put(3, Blocks.STONE);
            column(null);
            blocks.clear();
            put(-1, b);
            put(-4, Blocks.STONE);
            column(null);
        }
        blocks.clear();
        put(-1, Blocks.STONE);
        put(0, Blocks.SHORT_GRASS);
        column(new Terrain.Cell('.', 0, 4, null, false));
        blocks.put(new BlockPos(0, 2, 0), slab.setValue(SlabBlock.TYPE, SlabType.TOP));
        column(new Terrain.Cell('i', 0, 2.5, null, false));
    }

    private void beach() {
        for (Block sand : List.of(Blocks.SAND, Blocks.RED_SAND)) {
            blocks.clear();
            put(-1, sand);
            put(-4, Blocks.STONE);
            column(null); // A deeper floor doesn't stabilize floating sand.
            for (Block hazard : List.of(Blocks.WATER, Blocks.LAVA, Blocks.MAGMA_BLOCK, Blocks.POWDER_SNOW,
                    Blocks.OAK_SLAB, Blocks.GRAVEL, Blocks.FROSTED_ICE, Blocks.ICE, Blocks.TNT,
                    Blocks.SLIME_BLOCK, Blocks.OAK_LEAVES, Blocks.SUSPICIOUS_SAND)) {
                put(-2, hazard);
                column(null);
            }
            for (Block solid : List.of(Blocks.STONE, Blocks.SANDSTONE, Blocks.RED_SANDSTONE,
                    Blocks.DIRT, Blocks.GRASS_BLOCK)) {
                put(-2, solid);
                column(new Terrain.Cell('.', 0, 4, null, false));
            }
            column(null, new AABB(BlockPos.ZERO));
            put(0, sand);
            put(3, Blocks.STONE);
            column(new Terrain.Cell('i', 1, 3, null, false));
            put(2, Blocks.STONE);
            column(null);
            blocks.clear();
            for (int i=1; i<=8; i++) put(-i, i%2 == 0 ? Blocks.SAND : sand);
            put(-9, Blocks.SANDSTONE);
            column(new Terrain.Cell('.', 0, 4, null, false));
            put(-9, sand);
            put(-10, Blocks.STONE);
            column(null);

            blocks.clear();
            BlockPos floor = target.below();
            blocks.put(floor, sand.defaultBlockState());
            blocks.put(floor.below(), Blocks.SANDSTONE.defaultBlockState());
            check(Terrain.groundAim(this, floor, eye, context, List.of()) != null, "Stable beach");
            check(Terrain.pointedRay(this, eye, Vec3.atCenterOf(floor), context, end -> false) == null,
                    "Sand remains excluded from pointed block interactions");
            blocks.remove(floor.below());
            check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Lost beach support");
        }
    }

    private void canopy() {
        blocks.clear();
        BlockPos floor = BlockPos.ZERO.below();
        BlockState leaf = Blocks.OAK_LEAVES.defaultBlockState();
        Terrain.Cell top = new Terrain.Cell('.', 0, 4, null, false);
        // A forest spawn at the outermost supported edge of a crown.
        for (int i = 0; i < 6; i++)
            blocks.put(floor.east(i), leaf.setValue(LeavesBlock.DISTANCE, 6-i));
        blocks.put(floor.east(6), Blocks.OAK_LOG.defaultBlockState());
        column(top);
        column(null, new AABB(BlockPos.ZERO));
        put(1, Blocks.STONE);
        column(null);
        blocks.remove(BlockPos.ZERO.above());
        put(0, Blocks.FIRE);
        column(null);
        blocks.remove(BlockPos.ZERO);
        blocks.remove(floor.east(6));
        column(null); // Stale distances after the tree was cut.
        blocks.put(floor.east(6), Blocks.OAK_LOG.defaultBlockState());
        blocks.remove(floor.east(3));
        column(null);
        blocks.clear();
        blocks.put(floor, leaf.setValue(LeavesBlock.DISTANCE, LeavesBlock.DECAY_DISTANCE));
        column(null);
        BlockState permanent = leaf.setValue(LeavesBlock.PERSISTENT, true);
        blocks.put(floor, permanent);
        column(top);
        blocks.put(floor, permanent.setValue(LeavesBlock.WATERLOGGED, true));
        column(null);
        blocks.put(floor, permanent);
        put(0, Blocks.SAND);
        column(null);
        blocks.clear();
        blocks.put(target, permanent);
        check(Terrain.pointedRay(this, eye, Vec3.atCenterOf(target), context, end -> false) == null,
                "Leaf support does not enable pointed-block interactions");
    }

    private void winter() {
        blocks.clear();
        for (Block surface : List.of(Blocks.GRASS_BLOCK, Blocks.ICE, Blocks.PACKED_ICE, Blocks.BLUE_ICE)) {
            boolean ice = surface != Blocks.GRASS_BLOCK;
            put(-1, surface);
            if (ice) put(-2, Blocks.WATER);
            column(new Terrain.Cell('.', 0, 4, null, ice));
            for (int layers = 1; layers <= 8; layers++) {
                blocks.put(BlockPos.ZERO, Blocks.SNOW.defaultBlockState().setValue(SnowLayerBlock.LAYERS, layers));
                double height = (layers - 1) / 8.0;
                Terrain.Cell expected = new Terrain.Cell('.', height, height+4, null, ice && height <= .5);
                column(expected);
                // The nominal foot level rounds up on the higher layers.
                BlockPos feet = BlockPos.containing(0, height + .5, 0);
                check(expected.equals(Terrain.column(this, feet, List.of())), "Standing in snow");
            }
            blocks.clear();
        }
        for (Block hazard : List.of(Blocks.WATER, Blocks.LAVA, Blocks.POWDER_SNOW, Blocks.FROSTED_ICE,
                Blocks.MAGMA_BLOCK, Blocks.AIR)) {
            put(-1, hazard);
            for (int layers : List.of(1, 4, 8)) {
                blocks.put(BlockPos.ZERO, Blocks.SNOW.defaultBlockState().setValue(SnowLayerBlock.LAYERS, layers));
                column(null);
            }
        }
        blocks.clear();
        put(-1, Blocks.ICE);
        put(0, Blocks.WATER);
        column(null);
        put(0, Blocks.POWDER_SNOW);
        column(null);
        put(0, Blocks.SNOW);
        column(null, new AABB(BlockPos.ZERO));
        put(2, Blocks.STONE);
        column(new Terrain.Cell('i', 0, 2, null, true));
        blocks.put(BlockPos.ZERO, Blocks.SNOW.defaultBlockState().setValue(SnowLayerBlock.LAYERS, 4));
        column(null);
        blocks.clear();
        put(-6, Blocks.PACKED_ICE);
        column(null);
    }

    private Vec3 aim(BlockPos pos) {
        return Terrain.aim(this, pos, eye, context, end -> false);
    }

    private void landmarks() {
        blocks.clear();
        blocks.put(target, Blocks.CHEST.defaultBlockState());
        check(aim(target) != null, "Visible chest");
        check(Terrain.aim(this, target, eye, context, end -> true) == null, "Mob in sight line");
        BlockPos between = new BlockPos(0, 0, 2);
        for (Block b : List.of(Blocks.WATER, Blocks.STONE)) {
            blocks.put(between, b.defaultBlockState());
            blocks.put(between.above(), b.defaultBlockState());
            check(aim(target) == null, "Obstructed chest");
        }
        blocks.clear();
        for (Block b : List.of(Blocks.STONE, Blocks.IRON_DOOR, Blocks.TNT, Blocks.TRAPPED_CHEST)) {
            blocks.put(target, b.defaultBlockState());
            check(aim(target) == null, "Unexpected landmark");
        }
        for (Direction d : List.of(Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST)) {
            for (boolean open : List.of(true, false)) {
                BlockState door = Blocks.OAK_DOOR.defaultBlockState()
                        .setValue(DoorBlock.FACING, d).setValue(DoorBlock.OPEN, open);
                blocks.put(target, door);
                blocks.put(target.above(), door.setValue(DoorBlock.HALF, DoubleBlockHalf.UPPER));
                Vec3 hit = aim(target);
                check(hit != null && door.getShape(this, target).bounds().move(target.above()).contains(hit),
                        "Aim inside the actual door panel");
                check(hit.equals(aim(target.above())), "Same target for either half");
            }
        }
        blocks.clear();
        for (int i = 0; i <= 2; i++) blocks.put(target.above(i), Blocks.OAK_LOG.defaultBlockState());
        check(aim(target) != null, "Visible trunk");
        blocks.put(between.above(), Blocks.STONE.defaultBlockState());
        check(aim(target) == null, "Hidden trunk");
        blocks.remove(between.above());
        blocks.put(target.above(), Blocks.AIR.defaultBlockState());
        check(aim(target).y < 1, "Disconnected log is not the trunk");
    }

    private void ground() {
        blocks.clear();
        BlockPos floor = target.below();
        blocks.put(floor, Blocks.STONE.defaultBlockState());
        Vec3 top = Vec3.upFromBottomCenterOf(floor, 1);
        check(top.equals(Terrain.groundAim(this, floor, eye, context, List.of())), "Visible top center");
        check(Terrain.groundAim(this, floor, new Vec3(.5, -.5, .5), context, List.of()) == null,
                "Side face");
        check(Terrain.groundAim(this, floor, eye, context, List.of(new AABB(target))) == null, "Occupied");
        for (Block b : List.of(Blocks.WATER, Blocks.LAVA, Blocks.FIRE, Blocks.STONE, Blocks.POWDER_SNOW)) {
            blocks.put(target, b.defaultBlockState());
            check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Unsafe landing");
        }
        blocks.remove(target);
        blocks.put(target.above(), Blocks.STONE.defaultBlockState());
        check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Low ceiling");
        blocks.remove(target.above());
        blocks.put(new BlockPos(0, 0, 2), Blocks.STONE.defaultBlockState());
        check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Blocked line of sight");
        blocks.clear();
        for (Block b : List.of(Blocks.AIR, Blocks.OAK_SLAB, Blocks.SAND, Blocks.MAGMA_BLOCK, Blocks.FROSTED_ICE)) {
            blocks.put(floor, b.defaultBlockState());
            check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Unsafe support");
        }
    }

    private void groundCover() {
        blocks.clear();
        BlockPos floor = target.below();
        Vec3 top = Vec3.upFromBottomCenterOf(floor, 1);
        Vec3 end = eye.add(top.subtract(eye).normalize().scale(24));
        blocks.put(floor, Blocks.GRASS_BLOCK.defaultBlockState());
        BlockState litter = Blocks.LEAF_LITTER.defaultBlockState().setValue(SegmentableBlock.AMOUNT, 4);
        blocks.put(target, litter);
        var ordinary = clip(new ClipContext(eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, context));
        check(ordinary.getBlockPos().equals(target), "Ordinary interaction still targets litter");
        for (BlockState cover : List.of(litter, Blocks.SNOW.defaultBlockState(), Blocks.SHORT_GRASS.defaultBlockState(),
                Blocks.TALL_GRASS.defaultBlockState(), Blocks.FERN.defaultBlockState(),
                Blocks.SHORT_DRY_GRASS.defaultBlockState(), Blocks.TALL_DRY_GRASS.defaultBlockState(),
                Blocks.LARGE_FERN.defaultBlockState())) {
            blocks.put(target, cover);
            var hit = Terrain.groundRay(this, eye, end, context);
            check(hit.getType() == HitResult.Type.BLOCK && hit.getBlockPos().equals(floor)
                    && hit.getDirection() == Direction.UP, "Select grass block below dry cover");
            check(top.equals(Terrain.groundAim(this, floor, eye, context, List.of())), "Dry covered ground");
        }
        blocks.put(target, litter);
        check(Terrain.groundAim(this, floor, eye, context, List.of(new AABB(target))) == null, "Occupied litter");
        blocks.put(target.above(), Blocks.STONE.defaultBlockState());
        check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Low ceiling above litter");
        blocks.remove(target.above());
        BlockPos between = new BlockPos(0, 0, 2);
        for (Block b : List.of(Blocks.WATER, Blocks.LAVA, Blocks.COBWEB, Blocks.STONE)) {
            blocks.put(between, b.defaultBlockState());
            check(Terrain.groundRay(this, eye, end, context).getBlockPos().equals(between),
                    "Obstruction before covered ground");
            check(Terrain.groundAim(this, floor, eye, context, List.of()) == null, "Lost covered ground");
        }
    }

    private void pointed() {
        blocks.clear();
        Vec3 center = Vec3.atCenterOf(target);
        blocks.put(target, Blocks.STONE.defaultBlockState());
        for (Direction face : Direction.values()) {
            Vec3 from = center.relative(face, 10);
            var hit = Terrain.pointedRay(this, from, center, context, end -> false);
            check(hit != null && hit.getDirection() == face && hit.getBlockPos().equals(target), "Select " + face);
            check(hit.getLocation().equals(Terrain.pointedAim(this, target, from, context, end -> false, 10)),
                    "Recheck " + face);
        }
        blocks.clear();
        BlockPos high = new BlockPos(0, 50, 150);
        blocks.put(high, Blocks.OAK_LOG.defaultBlockState());
        check(Terrain.pointedAim(this, high, eye, context, end -> false, 192) != null, "High distant log");
        check(Terrain.pointedAim(this, high, eye, context, end -> false, 128) == null, "Out of range");
        check(Terrain.pointedAim(this, high, eye, context, end -> true, 192) == null, "Obstructed ray");
        blocks.clear();
        blocks.put(target, Blocks.STONE.defaultBlockState());
        BlockPos between = new BlockPos(0, 0, 2);
        for (Block b : List.of(Blocks.LAVA, Blocks.WATER, Blocks.POWDER_SNOW, Blocks.MAGMA_BLOCK,
                Blocks.FROSTED_ICE, Blocks.SAND, Blocks.TNT, Blocks.CHEST, Blocks.CRAFTING_TABLE)) {
            blocks.put(between, b.defaultBlockState());
            check(Terrain.pointedRay(this, new Vec3(.5,.5,.5), center, context, end -> false) == null,
                    "Rejected foreground block");
        }
        blocks.put(between, Blocks.STONE.defaultBlockState());
        check(Terrain.pointedAim(this, target, new Vec3(.5,.5,.5), context, end -> false, 32) == null,
                "Same material occluding original target");
        blocks.clear();
        check(Terrain.pointedRay(this, eye, center, context, end -> false) == null, "Empty crosshair");
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        // This standalone process has no resource packs. Bind the fixture tags
        // explicitly so log and ice checks exercise the same tag predicates.
        var registry = BuiltInRegistries.BLOCK;
        registry.prepareTagReload(new TagLoader.LoadResult<>(registry.key(), Map.of(
                BlockTags.LOGS, List.of(registry.wrapAsHolder(Blocks.OAK_LOG)),
                BlockTags.LEAVES, List.of(registry.wrapAsHolder(Blocks.OAK_LEAVES)),
                BlockTags.ICE, List.of(registry.wrapAsHolder(Blocks.ICE), registry.wrapAsHolder(Blocks.PACKED_ICE),
                        registry.wrapAsHolder(Blocks.BLUE_ICE), registry.wrapAsHolder(Blocks.FROSTED_ICE))))).apply();
        TerrainTest test = new TerrainTest();
        test.surfaces();
        test.beach();
        test.canopy();
        test.winter();
        test.landmarks();
        test.ground();
        test.groundCover();
        test.pointed();
        System.out.println("InputX terrain checks passed (" + test.checks + ")");
    }
}
