package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import java.util.List;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.StairsShape;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/** Local walking surfaces and line of sight to one previously chosen landmark. */
public final class Terrain {
    private static final int RADIUS = 10, SIZE = RADIUS * 2 + 1, VERTICAL = 4;
    private static final double[] TRUNK = {1.5, 1.15, .75, .45, .25, 1.9, 2.25};
    private static final double[] PANEL = {1.35, .5, 1.75, .3};
    private static final double[] CHEST = {.5, .75, .25};

    private Terrain() {}

    private static JsonObject point(BlockPos at) {
        JsonObject p = new JsonObject();
        p.addProperty("x", at.getX());
        p.addProperty("y", at.getY());
        p.addProperty("z", at.getZ());
        return p;
    }

    static boolean undergrowth(BlockState b) {
        return b.is(Blocks.SHORT_GRASS) || b.is(Blocks.TALL_GRASS) || b.is(Blocks.LEAF_LITTER)
                || b.is(Blocks.SHORT_DRY_GRASS) || b.is(Blocks.TALL_DRY_GRASS)
                || b.is(Blocks.FERN) || b.is(Blocks.LARGE_FERN);
    }

    private static boolean open(BlockState b) {
        return b.isAir() || b.getFluidState().isEmpty() && (undergrowth(b) || b.is(BlockTags.SAPLINGS)
                || b.is(BlockTags.FLOWERS) && !b.is(Blocks.WITHER_ROSE));
    }

    private static boolean support(BlockGetter level, BlockPos at, BlockState b) {
        if (!b.getFluidState().isEmpty() || b.getBlock() instanceof Fallable
                || b.getBlock() instanceof DoorBlock || b.is(BlockTags.LEAVES)
                || b.is(Blocks.MAGMA_BLOCK) || b.is(BlockTags.ICE) || b.is(Blocks.POWDER_SNOW)
                || b.is(Blocks.SLIME_BLOCK) || b.is(Blocks.HONEY_BLOCK) || b.is(Blocks.CACTUS)
                || b.is(BlockTags.CAMPFIRES)) return false;
        if (b.getBlock() instanceof StairBlock)
            return b.getValue(StairBlock.HALF) == Half.BOTTOM
                    && b.getValue(StairBlock.SHAPE) == StairsShape.STRAIGHT;
        return b.is(Blocks.DIRT_PATH) || b.getBlock() instanceof SlabBlock
                || b.isCollisionShapeFullBlock(level, at);
    }

    record Cell(char code, double height, double ceiling, Direction stair) {}

    static Cell column(BlockGetter level, BlockPos feet, List<AABB> occupied) {
        // Follow the surface contiguous with foot level. Never skip a blocked
        // landing to substitute a lower cave floor or the top of its roof.
        BlockPos floor = feet.below();
        if (open(level.getBlockState(feet))) {
            while (open(level.getBlockState(floor))) {
                if (floor.getY() < feet.getY() - VERTICAL) return null;
                floor = floor.below();
            }
        } else {
            do {
                floor = floor.above();
                if (floor.getY() >= feet.getY() + VERTICAL
                        || !support(level, floor, level.getBlockState(floor))) return null;
            } while (!open(level.getBlockState(floor.above())));
        }
        BlockState base = level.getBlockState(floor);
        if (!support(level, floor, base)) return null;
        double height = floor.getY() + base.getCollisionShape(level, floor).max(Direction.Axis.Y);
        if (Math.abs(height - feet.getY()) > VERTICAL) return null;
        double ceiling = height + 4;
        boolean indoor = false;
        for (int dy = 1; dy <= 8; dy++) {
            BlockPos at = floor.above(dy);
            BlockState b = level.getBlockState(at);
            if (open(b)) continue;
            var shape = b.getCollisionShape(level, at);
            // Unapproved non-solid blocks (fire, fluids, webs, berry bushes)
            // also limit clearance, even when Minecraft allows walking into them.
            double bottom = shape.isEmpty() || !b.getFluidState().isEmpty()
                    ? 0 : shape.min(Direction.Axis.Y);
            ceiling = Math.min(ceiling, at.getY() + bottom);
            if (ceiling - height < 1.8) return null;
            if (!shape.isEmpty() && !b.is(BlockTags.LEAVES)) {
                indoor = true;
                break;
            }
        }
        int x = feet.getX(), z = feet.getZ();
        for (AABB box : occupied) {
            if (box.intersects(x, height, z, x+1, ceiling, z+1)) {
                ceiling = Math.min(ceiling, box.minY);
                if (ceiling - height < 1.8) return null;
            }
        }
        Direction stair = base.getBlock() instanceof StairBlock ? base.getValue(StairBlock.FACING) : null;
        return new Cell(indoor ? 'i' : '.', height, ceiling, stair);
    }

    private static boolean loaded(ClientLevel level, BlockPos p) {
        return level.isInWorldBounds(p) && level.getWorldBorder().isWithinBounds(p)
                && level.getChunkSource().hasChunk(p.getX() >> 4, p.getZ() >> 4);
    }

    static Vec3 aim(BlockGetter level, BlockPos at, Vec3 eye, CollisionContext context,
                    Predicate<Vec3> obstructed) {
        BlockState state = level.getBlockState(at);
        boolean trunk = state.is(BlockTags.LOGS);
        boolean door = DoorBlock.isWoodenDoor(state);
        if (!trunk && !door && !state.is(Blocks.CHEST)) return null;
        BlockPos base = door && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER ? at.below() : at;
        // Aim at the panel itself, even when the door is edge-on or open.
        Vec3 center = door ? state.getShape(level, at).bounds().move(base).getCenter()
                           : Vec3.atCenterOf(base);
        for (double dy : trunk ? TRUNK : door ? PANEL : CHEST) {
            Vec3 target = new Vec3(center.x, base.getY() + dy, center.z);
            var hit = level.clip(new ClipContext(eye, target, ClipContext.Block.OUTLINE,
                                                ClipContext.Fluid.ANY, context));
            BlockPos p = hit.getBlockPos();
            if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()
                    || p.getX() != base.getX() || p.getZ() != base.getZ()) continue;
            int offset = p.getY() - base.getY();
            if (offset < 0 || offset > (trunk ? 2 : door ? 1 : 0)
                    || !level.getBlockState(p).is(state.getBlock())) continue;
            if (offset == 2 && !level.getBlockState(base.above()).is(state.getBlock())) continue;
            if (!obstructed.test(hit.getLocation())) return target;
        }
        return null;
    }

    private static List<AABB> occupied(ClientLevel level, LocalPlayer player, AABB area) {
        return level.getEntities(player, area,
                e -> e.isPickable() || e instanceof FallingBlockEntity || e instanceof LivingEntity && e.isAlive())
                .stream().map(e -> e instanceof FallingBlockEntity
                        ? e.getBoundingBox().expandTowards(0, -16, 0) : e.getBoundingBox()).toList();
    }

    private static boolean obstructed(ClientLevel level, LocalPlayer player, Vec3 eye, Vec3 surface) {
        return !level.getEntities(player, new AABB(eye, surface).inflate(.1),
                e -> e.isPickable() && (e.getBoundingBox().contains(eye)
                        || e.getBoundingBox().clip(eye, surface).isPresent())).isEmpty();
    }

    private static boolean top(BlockHitResult hit) {
        return hit.getType() == HitResult.Type.BLOCK && !hit.isInside() && !hit.isWorldBorderHit()
                && hit.getDirection() == Direction.UP;
    }

    // Ground selection and revalidation must see the same supporting surface.
    // Leave the normal outline and fluid tests intact for everything else.
    static BlockHitResult groundRay(BlockGetter level, Vec3 eye, Vec3 end, CollisionContext context) {
        return level.clip(new ClipContext(eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, context) {
            @Override
            public VoxelShape getBlockShape(BlockState state, BlockGetter world, BlockPos at) {
                if (undergrowth(state) && state.getFluidState().isEmpty()) return Shapes.empty();
                return super.getBlockShape(state, world, at);
            }
        });
    }

    static Vec3 groundAim(BlockGetter level, BlockPos at, Vec3 eye, CollisionContext context,
                          List<AABB> occupied) {
        BlockState floor = level.getBlockState(at);
        if (!floor.isCollisionShapeFullBlock(level, at) || floor.hasBlockEntity()
                || !floor.isFaceSturdy(level, at, Direction.UP)) return null;
        Cell cell = column(level, at.above(), occupied);
        if (cell == null || cell.height() != at.getY() + 1) return null;
        Vec3 target = Vec3.upFromBottomCenterOf(at, 1);
        // Extend just through the top surface to include the endpoint.
        Vec3 end = eye.add(target.subtract(eye).scale(1.00001));
        var hit = groundRay(level, eye, end, context);
        return top(hit) && hit.getBlockPos().equals(at) ? target : null;
    }

    private static JsonObject focus(ClientLevel level, LocalPlayer player, BlockPos at, boolean ground) {
        JsonObject out = point(at);
        out.addProperty("visible", false);
        out.addProperty("id", "");
        out.addProperty("aim", at.getY() + .5);
        Vec3 eye = player.getEyePosition();
        Vec3 middle = Vec3.upFromBottomCenterOf(at, ground ? 1 : .5);
        if (eye.distanceToSqr(middle) > (ground ? 26 * 26 : 36 * 36) || !loaded(level, at)) return out;
        BlockPos origin = BlockPos.containing(eye);
        for (int x = Math.min(origin.getX(), at.getX()) >> 4; x <= Math.max(origin.getX(), at.getX()) >> 4; x++)
            for (int z = Math.min(origin.getZ(), at.getZ()) >> 4; z <= Math.max(origin.getZ(), at.getZ()) >> 4; z++)
                if (!level.getChunkSource().hasChunk(x, z)) return out;
        Vec3 target;
        if (ground) {
            target = groundAim(level, at, eye, CollisionContext.of(player),
                    occupied(level, player, new AABB(at).expandTowards(0, 8, 0)));
            if (target != null && obstructed(level, player, eye, target)) return out;
        } else {
            target = aim(level, at, eye, CollisionContext.of(player),
                    surface -> obstructed(level, player, eye, surface));
        }
        if (target == null) return out;
        out.addProperty("visible", true);
        out.addProperty("id", Observe.block(level.getBlockState(at)));
        out.addProperty("aim", target.y);
        out.addProperty("aimX", target.x);
        out.addProperty("aimZ", target.z);
        return out;
    }

    public static JsonObject ground(Minecraft mc) {
        if (!LocalView.available(mc)) throw new IllegalStateException("No private single-player view");
        JsonObject out = Observe.read(mc, "state");
        out.add("ground", JsonNull.INSTANCE);
        LocalPlayer player = mc.player;
        Vec3 eye = player.getEyePosition();
        Vec3 end = eye.add(player.getViewVector(1).scale(24));
        var hit = groundRay(mc.level, eye, end, CollisionContext.of(player));
        if (!top(hit) || eye.distanceToSqr(hit.getLocation()) > 24 * 24
                || obstructed(mc.level, player, eye, hit.getLocation())) return out;
        BlockPos at = hit.getBlockPos();
        JsonObject pin = focus(mc.level, player, at, true);
        if (!pin.get("visible").getAsBoolean()) return out;
        JsonObject floor = point(at);
        floor.add("id", pin.get("id"));
        floor.add("aim", pin.get("aim"));
        out.add("ground", floor);
        return out;
    }

    public static JsonObject read(Minecraft mc, String[] a) {
        boolean ground = a.length == 5 && "ground".equals(a[4]);
        if (!LocalView.available(mc) || (a.length != 1 && a.length != 4 && !ground) || !"terrain".equals(a[0]))
            throw new IllegalArgumentException("Invalid terrain request");
        ClientLevel level = mc.level;
        LocalPlayer player = mc.player;
        BlockPos center = BlockPos.containing(player.getX(), player.getY() + .5, player.getZ());
        BlockPos start = center.offset(-RADIUS, 0, -RADIUS);
        JsonObject out = Observe.read(mc, "state");
        out.addProperty("x0", start.getX());
        out.addProperty("y0", start.getY());
        out.addProperty("z0", start.getZ());
        List<AABB> occupied = occupied(level, player, new AABB(center).inflate(RADIUS, VERTICAL + 4, RADIUS));
        JsonArray terrain = new JsonArray(SIZE), heights = new JsonArray(SIZE);
        JsonArray ceiling = new JsonArray(SIZE), steps = new JsonArray();
        for (int dz = 0; dz < SIZE; dz++) {
            StringBuilder row = new StringBuilder(SIZE);
            JsonArray y = new JsonArray(SIZE), clear = new JsonArray(SIZE);
            for (int dx = 0; dx < SIZE; dx++) {
                BlockPos feet = start.offset(dx, 0, dz);
                Cell cell = loaded(level, feet) ? column(level, feet, occupied) : null;
                if (cell == null) {
                    row.append('#');
                    y.add(JsonNull.INSTANCE);
                    clear.add(JsonNull.INSTANCE);
                    continue;
                }
                row.append(cell.code());
                y.add(cell.height());
                clear.add(cell.ceiling());
                if (cell.stair() != null) {
                    JsonObject step = point(BlockPos.containing(feet.getX(), cell.height()-1, feet.getZ()));
                    step.addProperty("facing", cell.stair().getName());
                    steps.add(step);
                }
            }
            terrain.add(row.toString());
            heights.add(y);
            ceiling.add(clear);
        }
        out.add("terrain", terrain);
        out.add("heights", heights);
        out.add("ceiling", ceiling);
        out.add("steps", steps);
        if (a.length >= 4)
            out.add("focus", focus(level, player, new BlockPos(Integer.parseInt(a[1]),
                    Integer.parseInt(a[2]), Integer.parseInt(a[3])), ground));
        return out;
    }
}
