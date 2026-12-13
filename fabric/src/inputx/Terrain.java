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
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.SnowLayerBlock;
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
    private static final double[] PANEL = {1.35, .5, 1.75, .3};
    private static final double[] CHEST = {.5, .75, .25};

    private Terrain() {}

    // A ray obscured by a hill and an unloaded or missing trunk are
    // different observations. Remember only a previously visible column
    // on this connection. Recheck the live blocks on EVERY sample.
    static final class TreeTrack {
        private BlockPos base;
        private String id;
        private int height;

        void clear() {
            base = null;
        }

        void observe(BlockGetter level, BlockPos at, boolean visible, JsonObject out) {
            if (!visible && !at.equals(base)) {
                clear();
                return;
            }
            int current = Visible.height(level, at);
            // Report even a single remaining log so a visible stump cannot
            // pass as the original tree on a controller using height checks.
            if (visible && current > 0) out.addProperty("height", current);
            if (current < 2) {
                clear();
                return;
            }
            String block = Observe.block(level.getBlockState(at));
            if (visible) {
                base = at.immutable();
                height = current;
                id = block;
            } else if (height == current && block.equals(id)) {
                // Leave visible=false. This is never a new aim point.
                out.addProperty("tracked", true);
                out.addProperty("id", id);
                out.addProperty("height", height);
            } else clear();
        }
    }

    static final TreeTrack tree = new TreeTrack();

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
        // The first layer has an outline but no collision. Stand on its support.
        return b.isAir() || b.getFluidState().isEmpty() && (undergrowth(b) || b.is(BlockTags.SAPLINGS)
                || b.is(Blocks.SNOW) && b.getValue(SnowLayerBlock.LAYERS) == 1
                || b.is(BlockTags.FLOWERS) && !b.is(Blocks.WITHER_ROSE));
    }

    private static boolean ice(BlockState b) {
        return b.is(Blocks.ICE) || b.is(Blocks.PACKED_ICE) || b.is(Blocks.BLUE_ICE);
    }

    private static boolean support(BlockGetter level, BlockPos at, BlockState b) {
        if (!b.getFluidState().isEmpty() || b.getBlock() instanceof Fallable
                || b.getBlock() instanceof DoorBlock || b.is(BlockTags.LEAVES)
                || b.is(Blocks.MAGMA_BLOCK) || b.is(Blocks.POWDER_SNOW) || b.is(Blocks.FROSTED_ICE)
                || b.is(BlockTags.ICE) && !ice(b)
                || b.is(Blocks.SLIME_BLOCK) || b.is(Blocks.HONEY_BLOCK) || b.is(Blocks.CACTUS)
                || b.is(BlockTags.CAMPFIRES)) return false;
        if (b.is(Blocks.SNOW)) {
            // Layered snow must rest on safe terrain, never mask a hazard.
            BlockPos below = at.below();
            BlockState under = level.getBlockState(below);
            return !under.is(Blocks.SNOW) && under.isFaceSturdy(level, below, Direction.UP)
                    && support(level, below, under);
        }
        if (b.getBlock() instanceof StairBlock)
            return b.getValue(StairBlock.HALF) == Half.BOTTOM
                    && b.getValue(StairBlock.SHAPE) == StairsShape.STRAIGHT;
        return b.is(Blocks.DIRT_PATH) || b.getBlock() instanceof SlabBlock
                || b.isCollisionShapeFullBlock(level, at);
    }

    // A tree can lose its logs before vanilla updates the leaf distances.
    // Follow strictly decreasing distances on this observation (at most six
    // steps), never treating an old distance or an unloaded chunk as support.
    private static boolean attachedLeaf(BlockGetter level, BlockPos at, int distance) {
        if (distance >= LeavesBlock.DECAY_DISTANCE) return false;
        for (Direction direction : Direction.values()) {
            BlockPos next = at.relative(direction);
            if (level instanceof ClientLevel client && !loaded(client, next)) continue;
            BlockState state = level.getBlockState(next);
            if (distance == 1) {
                if (state.is(BlockTags.LOGS)) return true;
            } else if (state.getBlock() instanceof LeavesBlock
                    && state.getValue(LeavesBlock.DISTANCE) == distance-1
                    && attachedLeaf(level, next, distance-1)) return true;
        }
        return false;
    }

    // Walking only. Keep Fallable blocks out of the normal support and
    // interaction checks. A floating beach can collapse on a block update.
    private static boolean walkingSupport(BlockGetter level, BlockPos at, BlockState b) {
        if (b.getBlock() instanceof LeavesBlock) {
            return b.getFluidState().isEmpty() && b.isCollisionShapeFullBlock(level, at)
                    && (b.getValue(LeavesBlock.PERSISTENT)
                        || attachedLeaf(level, at, b.getValue(LeavesBlock.DISTANCE)));
        }
        int layers = 0;
        while (b.is(Blocks.SAND) || b.is(Blocks.RED_SAND)) {
            if (++layers > 8 || !b.getFluidState().isEmpty()
                    || !b.isCollisionShapeFullBlock(level, at)) return false;
            at = at.below();
            if (at.getY() < level.getMinY()) return false;
            b = level.getBlockState(at);
        }
        if (layers > 0 && (b.hasBlockEntity() || b.isSignalSource() || b.is(Blocks.TNT)
                || b.is(Blocks.SNOW) || ice(b) || !b.isCollisionShapeFullBlock(level, at)
                || !b.isFaceSturdy(level, at, Direction.UP))) return false;
        return support(level, at, b);
    }

    record Cell(char code, double height, double ceiling, Direction stair, boolean slippery) {}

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
                        || !walkingSupport(level, floor, level.getBlockState(floor))) return null;
            } while (!open(level.getBlockState(floor.above())));
        }
        BlockState base = level.getBlockState(floor);
        if (!walkingSupport(level, floor, base)) return null;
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
        // Vanilla samples friction just over half a block below the feet.
        // Thin snow on ice can therefore still leave the player coasting.
        BlockState friction = height <= floor.getY() + .5 ? level.getBlockState(floor.below()) : base;
        return new Cell(indoor ? 'i' : '.', height, ceiling, stair, ice(friction));
    }

    private static boolean loaded(ClientLevel level, BlockPos p) {
        return level.isInWorldBounds(p) && level.getWorldBorder().isWithinBounds(p)
                && level.getChunkSource().hasChunk(p.getX() >> 4, p.getZ() >> 4);
    }

    static Vec3 aim(BlockGetter level, BlockPos at, Vec3 eye, CollisionContext context,
                    Predicate<Vec3> obstructed) {
        BlockState state = level.getBlockState(at);
        if (state.is(BlockTags.LOGS)) return Visible.treeAim(level, at, eye, context, obstructed);
        boolean door = DoorBlock.isWoodenDoor(state);
        if (!door && !state.is(Blocks.CHEST)) return null;
        BlockPos base = door && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.UPPER ? at.below() : at;
        // Aim at the panel itself, even when the door is edge-on or open.
        Vec3 center = door ? state.getShape(level, at).bounds().move(base).getCenter()
                           : Vec3.atCenterOf(base);
        for (double dy : door ? PANEL : CHEST) {
            Vec3 target = new Vec3(center.x, base.getY() + dy, center.z);
            var hit = level.clip(new ClipContext(eye, target, ClipContext.Block.OUTLINE,
                                                ClipContext.Fluid.ANY, context));
            BlockPos p = hit.getBlockPos();
            if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()
                    || p.getX() != base.getX() || p.getZ() != base.getZ()) continue;
            int offset = p.getY() - base.getY();
            if (offset < 0 || offset > (door ? 1 : 0)
                    || !level.getBlockState(p).is(state.getBlock())) continue;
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
                if (state.getFluidState().isEmpty() && (undergrowth(state)
                        || state.is(Blocks.SNOW) && state.getValue(SnowLayerBlock.LAYERS) == 1))
                    return Shapes.empty();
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

    private static JsonObject focus(ClientLevel level, LocalPlayer player, BlockPos at, boolean ground, int range) {
        JsonObject out = point(at);
        out.addProperty("visible", false);
        out.addProperty("id", "");
        out.addProperty("aim", at.getY() + .5);
        Vec3 eye = player.getEyePosition();
        Vec3 middle = Vec3.upFromBottomCenterOf(at, ground ? 1 : .5);
        // A high visible crown can be closer than the foot of the tree.
        if (ground) tree.clear();
        if (Math.hypot(eye.x-middle.x, eye.z-middle.z) > range+5 || !loaded(level, at)) {
            tree.clear();
            return out;
        }
        BlockPos origin = BlockPos.containing(eye);
        for (int x = Math.min(origin.getX(), at.getX()) >> 4; x <= Math.max(origin.getX(), at.getX()) >> 4; x++)
            for (int z = Math.min(origin.getZ(), at.getZ()) >> 4; z <= Math.max(origin.getZ(), at.getZ()) >> 4; z++)
                if (!level.getChunkSource().hasChunk(x, z)) {
                    tree.clear();
                    return out;
                }
        Vec3 target;
        if (ground) {
            target = groundAim(level, at, eye, CollisionContext.of(player),
                    occupied(level, player, new AABB(at).expandTowards(0, 8, 0)));
            if (target != null && obstructed(level, player, eye, target)) return out;
        } else {
            target = aim(level, at, eye, CollisionContext.of(player),
                    surface -> obstructed(level, player, eye, surface));
        }
        if (target == null || eye.distanceToSqr(target) > range*range) {
            if (!ground && target == null && eye.distanceToSqr(middle) <= range*range)
                tree.observe(level, at, false, out);
            else tree.clear();
            return out;
        }
        if (!ground) tree.observe(level, at, true, out);
        if (!ground && level.getBlockState(BlockPos.containing(target)).is(BlockTags.LEAVES))
            out.addProperty("crown", true);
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
        int range = Visible.range(mc);
        out.addProperty("renderDistance", range);
        Vec3 end = eye.add(player.getViewVector(1).scale(range));
        var hit = groundRay(mc.level, eye, end, CollisionContext.of(player));
        if (!top(hit) || eye.distanceToSqr(hit.getLocation()) > range * range
                || obstructed(mc.level, player, eye, hit.getLocation())) return out;
        BlockPos at = hit.getBlockPos();
        JsonObject pin = focus(mc.level, player, at, true, range);
        if (!pin.get("visible").getAsBoolean()) return out;
        JsonObject floor = point(at);
        floor.add("id", pin.get("id"));
        floor.add("aim", pin.get("aim"));
        out.add("ground", floor);
        return out;
    }

    // Do not skip grass, snow, or any other outline here. The first face under
    // the crosshair is the only possible destination, even on an overhead wall.
    static BlockHitResult pointedRay(BlockGetter level, Vec3 from, Vec3 end, CollisionContext context,
                                      Predicate<Vec3> obstructed) {
        var hit = level.clip(new ClipContext(from, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, context));
        if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()) return null;
        BlockPos at = hit.getBlockPos();
        BlockState b = level.getBlockState(at);
        if (!b.isCollisionShapeFullBlock(level, at) || !support(level, at, b)
                || b.hasBlockEntity() || b.isSignalSource() || b.is(Blocks.TNT) || b.is(Blocks.CRAFTING_TABLE)
                || !BuiltInRegistries.BLOCK.getKey(b.getBlock()).getNamespace().equals("minecraft")
                || level instanceof ClientLevel client && (!loaded(client, at) || b.getMenuProvider(client, at) != null)
                || obstructed.test(hit.getLocation())) return null;
        return hit;
    }

    static Vec3 pointedAim(BlockGetter level, BlockPos at, Vec3 eye, CollisionContext context,
                           Predicate<Vec3> obstructed, int range) {
        if (new AABB(at).distanceToSqr(eye) > range * range) return null;
        // A long, shallow ray to the center can hit the neighboring floor.
        // Recheck the six face centers too, stopping at the first visible one.
        Vec3 center = Vec3.atCenterOf(at);
        for (int i = -1; i < 6; i++) {
            Vec3 sample = i < 0 ? center : center.relative(Direction.values()[i], .49999);
            var hit = pointedRay(level, eye, sample, context, obstructed);
            if (hit != null && at.equals(hit.getBlockPos()) && eye.distanceToSqr(hit.getLocation()) <= range * range)
                return hit.getLocation();
        }
        return null;
    }

    private static JsonObject pointedBlock(ClientLevel level, BlockPos at, Vec3 aim) {
        JsonObject result = point(at);
        result.addProperty("kind", "pointed");
        result.addProperty("id", Observe.block(level.getBlockState(at)));
        result.addProperty("aim", aim.y);
        result.addProperty("aimX", aim.x);
        result.addProperty("aimZ", aim.z);
        return result;
    }

    public static JsonObject pointed(Minecraft mc) {
        if (!LocalView.available(mc)) throw new IllegalStateException("No private single-player view");
        JsonObject out = Observe.read(mc, "state");
        out.add("pointed", JsonNull.INSTANCE);
        Visible view = new Visible(mc, out);
        var camera = mc.gameRenderer.mainCamera();
        if (!camera.isInitialized() || camera.isDetached() || camera.entity() != mc.player) return out;
        Vec3 from = camera.position();
        var forward = camera.forwardVector();
        Vec3 end = from.add(new Vec3(forward.x(), forward.y(), forward.z()).normalize().scale(Visible.range(mc)));
        var hit = pointedRay(mc.level, from, end, view.context, view::obstructed);
        if (hit == null || !view.inFrame(hit.getLocation())) return out;
        // A partial-tick camera can be offset from the player's current eye.
        if (!view.eye.equals(from) && mc.level.clip(new ClipContext(view.eye,
                view.eye.lerp(hit.getLocation(), .99999), ClipContext.Block.OUTLINE,
                ClipContext.Fluid.ANY, view.context)).getType() != HitResult.Type.MISS) return out;
        out.add("pointed", pointedBlock(mc.level, hit.getBlockPos(), hit.getLocation()));
        return out;
    }

    private static JsonObject pointedFocus(Minecraft mc, BlockPos at, int range, JsonObject out) {
        Visible view = new Visible(mc, out);
        Vec3 aim = loaded(mc.level, at) ? pointedAim(mc.level, at, view.eye, view.context,
                view::obstructed, range) : null;
        if (aim == null) {
            JsonObject hidden = point(at);
            hidden.addProperty("visible", false);
            hidden.addProperty("id", "");
            hidden.addProperty("aim", at.getY() + .5);
            return hidden;
        }
        JsonObject pin = pointedBlock(mc.level, at, aim);
        pin.addProperty("visible", true);
        return pin;
    }

    public static JsonObject read(Minecraft mc, String[] a) {
        boolean ground = a.length == 5 && "ground".equals(a[4]);
        boolean pointed = a.length == 5 && "pointed".equals(a[4]);
        if (a.length != 4) tree.clear();
        if (!LocalView.available(mc) || (a.length != 1 && a.length != 4 && !ground && !pointed) || !"terrain".equals(a[0]))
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
        JsonArray ceiling = new JsonArray(SIZE), steps = new JsonArray(), slippery = new JsonArray(SIZE);
        for (int dz = 0; dz < SIZE; dz++) {
            StringBuilder row = new StringBuilder(SIZE), iceRow = new StringBuilder(SIZE);
            JsonArray y = new JsonArray(SIZE), clear = new JsonArray(SIZE);
            for (int dx = 0; dx < SIZE; dx++) {
                BlockPos feet = start.offset(dx, 0, dz);
                Cell cell = loaded(level, feet) ? column(level, feet, occupied) : null;
                iceRow.append(cell != null && cell.slippery() ? 'i' : '.');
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
            slippery.add(iceRow.toString());
            heights.add(y);
            ceiling.add(clear);
        }
        out.add("terrain", terrain);
        out.add("heights", heights);
        out.add("ceiling", ceiling);
        out.add("steps", steps);
        out.add("slippery", slippery);
        int range = Visible.range(mc);
        out.addProperty("renderDistance", range);
        if (a.length >= 4) {
            BlockPos at = new BlockPos(Integer.parseInt(a[1]), Integer.parseInt(a[2]), Integer.parseInt(a[3]));
            out.add("focus", pointed ? pointedFocus(mc, at, range, out) : focus(level, player, at, ground, range));
        }
        return out;
    }
}
