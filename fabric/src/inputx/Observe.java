package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.StairsShape;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** Client-thread observations only. No server queries, game actions or retained game references. */
public final class Observe {
    private static final double[] BARK_HEIGHTS = {1.5, 1.15, .75, .45, .25, 1.9, 2.25};
    private static final int[] FLOOR_OFFSETS = {0, 1, -1};
    private final ClientLevel level;
    private final LocalPlayer player;
    private final Vec3 eye;
    private final BlockPos center;

    private Observe(Minecraft mc) {
        level = mc.level;
        player = mc.player;
        eye = player.getEyePosition();
        // Village paths are 1/16 lower than the adjacent grass.
        center = BlockPos.containing(player.getX(), player.getY() + .5, player.getZ());
    }

    public static JsonObject read(Minecraft mc, String query) {
        Observe view = new Observe(mc);
        JsonObject out = view.state(mc);
        switch (query) {
            case "state" -> {}
            case "near" -> view.near(out);
            case "trees" -> {
                view.near(out);
                view.trees(mc, out);
            }
            case "plot" -> view.plots(out);
            case "tables" -> view.tables(out);
            case "drops" -> drops(mc, out);
            default -> throw new IllegalArgumentException("Unknown observation");
        }
        return out;
    }

    private static JsonObject point(BlockPos pos) {
        JsonObject o = new JsonObject();
        o.addProperty("x", pos.getX());
        o.addProperty("y", pos.getY());
        o.addProperty("z", pos.getZ());
        return o;
    }

    private static String item(ItemStack stack) {
        return stack.isEmpty() ? "air" : BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath();
    }

    static String block(BlockState state) {
        return BuiltInRegistries.BLOCK.getKey(state.getBlock()).getPath();
    }

    private JsonObject state(Minecraft mc) {
        JsonObject o = new JsonObject();
        o.addProperty("x", player.getX());
        o.addProperty("y", player.getY());
        o.addProperty("z", player.getZ());
        o.addProperty("eye", eye.y);
        o.addProperty("yaw", player.getYRot());
        o.addProperty("pitch", player.getXRot());
        o.addProperty("reach", player.blockInteractionRange());
        o.addProperty("flying", player.getAbilities().flying);
        o.addProperty("grounded", player.onGround());
        o.addProperty("creative", player.isCreative());
        o.addProperty("survival", player.gameMode() == net.minecraft.world.level.GameType.SURVIVAL);
        o.addProperty("selected", player.getInventory().getSelectedSlot());
        o.addProperty("offhand", item(player.getOffhandItem()));
        JsonArray items = new JsonArray(36);
        for (int i = 0; i < 36; i++) items.add(item(player.getInventory().getItem(i)));
        o.add("items", items);
        JsonArray counts = new JsonArray(36);
        for (int i = 0; i < 36; i++) counts.add(player.getInventory().getItem(i).getCount());
        o.add("counts", counts);
        String target = null;
        if (mc.hitResult instanceof BlockHitResult hit && hit.getType() == HitResult.Type.BLOCK) {
            JsonObject b = point(hit.getBlockPos());
            target = block(level.getBlockState(hit.getBlockPos()));
            b.addProperty("face", hit.getDirection().getName());
            b.addProperty("id", target);
            o.add("hit", b);
        } else {
            o.add("hit", JsonNull.INSTANCE);
        }
        o.add("signals", Signals.read(mc, target));
        return o;
    }

    private BlockHitResult ray(Vec3 target) {
        return level.clip(new ClipContext(eye, target, ClipContext.Block.OUTLINE,
                                         ClipContext.Fluid.ANY, player));
    }

    static void drops(Minecraft mc, JsonObject out) {
        JsonArray drops = new JsonArray();
        out.add("drops", drops);
        var p = mc.player;
        for (var e : mc.level.getEntitiesOfClass(ItemEntity.class, p.getBoundingBox().inflate(12))) {
            if (drops.size() >= 48) break;
            if (!e.isAlive() || e.isInvisible() || e.distanceToSqr(p) > 144) continue;
            String id = item(e.getItem());
            if (!id.endsWith("_log") && !id.endsWith("_stem") && !id.equals("cobblestone")) continue;
            Vec3 to = e.getBoundingBox().getCenter();
            if (mc.level.clip(new ClipContext(p.getEyePosition(),to,ClipContext.Block.COLLIDER,
                                             ClipContext.Fluid.ANY,p)).getType() != HitResult.Type.MISS) continue;
            JsonObject d = new JsonObject();
            d.addProperty("id", id);
            d.addProperty("entity", e.getId());
            d.addProperty("count", e.getItem().getCount());
            d.addProperty("x", e.getX());
            d.addProperty("y", e.getY());
            d.addProperty("z", e.getZ());
            drops.add(d);
        }
    }

    private void tables(JsonObject out) {
        JsonArray tables = new JsonArray();
        out.add("tables", tables);
        double range = Math.min(6,player.blockInteractionRange());
        int r = (int)Math.ceil(range)+1;
        for (var pos : BlockPos.betweenClosed(center.offset(-r,-r,-r),center.offset(r,r,r))) {
            if (!loaded(pos) || !level.getBlockState(pos).is(Blocks.CRAFTING_TABLE)) continue;
            Vec3 aim = Vec3.atCenterOf(pos);
            var hit = ray(aim);
            if (hit.getType() != HitResult.Type.BLOCK || !hit.getBlockPos().equals(pos)
                    || eye.distanceToSqr(hit.getLocation()) > range*range || hit.isInside()) continue;
            JsonObject table = point(pos);
            table.addProperty("aimX",aim.x);
            table.addProperty("aim",aim.y);
            table.addProperty("aimZ",aim.z);
            tables.add(table);
        }
    }

    private boolean loaded(BlockPos p) {
        return level.getChunkSource().hasChunk(p.getX() >> 4, p.getZ() >> 4);
    }

    private void plots(JsonObject out) {
        JsonArray plots = new JsonArray();
        out.add("plots", plots);
        double range = Math.min(6, player.blockInteractionRange());
        int radius = (int)Math.ceil(range);
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                BlockPos ground = center.offset(dx, -1, dz);
                Vec3 target = Vec3.atCenterOf(ground).add(0, .499, 0);
                if (eye.distanceToSqr(target) > range*range || !loaded(ground)) continue;
                BlockState soil = level.getBlockState(ground);
                // In 26.4 the narrower "dirt" tag excludes grass blocks and podzol.
                if (!soil.is(BlockTags.SUBSTRATE_OVERWORLD) || !soil.isCollisionShapeFullBlock(level, ground)) continue;
                BlockPos above = ground.above();
                BlockState top = level.getBlockState(above);
                JsonObject plot = point(ground);
                plot.addProperty("soil", block(soil));
                plot.addProperty("top", block(top));
                BlockHitResult hit = ray(target);
                boolean clear = top.isAir() && hit.getType() == HitResult.Type.BLOCK
                        && hit.getBlockPos().equals(ground) && hit.getDirection() == Direction.UP
                        && !player.getBoundingBox().intersects(above)
                        && level.getEntities(player, new AABB(above), Entity::isPickable).isEmpty();
                plot.addProperty("clear", clear);
                plots.add(plot);
            }
        }
    }

    private void trees(Minecraft mc, JsonObject out) {
        JsonArray trees = new JsonArray();
        out.add("trees", trees);
        // Project each candidate into the current first-person frustum.
        Vec3 forward = Vec3.directionFromRotation(player.getXRot(), player.getYRot());
        Vec3 side = Vec3.directionFromRotation(0, player.getYRot() + 90);
        Vec3 up = side.cross(forward);
        double vertical = Math.tan(Math.toRadians(mc.options.fov().get() / 2.0));
        double horizontal = vertical * mc.getWindow().getWidth() / Math.max(1, mc.getWindow().getHeight());
        for (int dx = -32; dx <= 32; dx++) {
            for (int dz = -32; dz <= 32; dz++) {
                double x = center.getX()+dx+.5-eye.x, z = center.getZ()+dz+.5-eye.z;
                if (x*x + z*z > 32*32) continue;
                // Slopes may place a visible trunk above or below our feet.
                // Cull columns outside the horizontal view before scanning Y.
                double ahead = -x*Math.sin(Math.toRadians(player.getYRot()))
                              + z*Math.cos(Math.toRadians(player.getYRot()));
                if (ahead < -Math.abs(forward.y)*9) continue;
                BlockPos column = center.offset(dx, 0, dz);
                if (!loaded(column)) continue;
                BlockPos base = null;
                for (int offset = -6; offset <= 6; offset++) {
                    BlockPos candidate = column.above(offset);
                    if (level.getBlockState(candidate).is(BlockTags.LOGS)
                            && level.getBlockState(candidate.below()).is(BlockTags.SUBSTRATE_OVERWORLD)) {
                        base = candidate;
                        break;
                    }
                }
                if (base == null) continue;
                int height = 1;
                while (height < 18 && level.getBlockState(base.above(height)).is(BlockTags.LOGS)) height++;
                if (height < 2 || !canopy(base.above(height - 1))) continue;
                // Low leaves sometimes hide everything except the bottom half
                // of a log. Require the first actual intersection to be bark.
                for (double dy : BARK_HEIGHTS) {
                    if (dy >= height) continue;
                    Vec3 target = Vec3.upFromBottomCenterOf(base, dy);
                    Vec3 v = target.subtract(eye);
                    double depth = forward.dot(v);
                    if (depth <= 0 || Math.abs(side.dot(v)) >= depth*horizontal
                            || Math.abs(up.dot(v)) >= depth*vertical) continue;
                    BlockHitResult hit = ray(target);
                    if (hit.getType() != HitResult.Type.BLOCK || hit.getBlockPos().getX() != base.getX()
                            || hit.getBlockPos().getZ() != base.getZ()
                            || !level.getBlockState(hit.getBlockPos()).is(BlockTags.LOGS)) continue;
                    if (!level.getEntities(player, new AABB(eye, target).inflate(.1),
                            e -> e.isPickable() && e.getBoundingBox().clip(eye, target).isPresent()).isEmpty()) continue;
                    JsonObject tree = point(base);
                    tree.addProperty("id", block(level.getBlockState(base)));
                    tree.addProperty("height", height);
                    tree.addProperty("aim", target.y);
                    trees.add(tree);
                    break;
                }
            }
        }
    }

    private boolean canopy(BlockPos crown) {
        int count = 0;
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                for (int dy = 0; dy <= 1; dy++) {
                    if (level.getBlockState(crown.offset(dx, dy, dz)).is(BlockTags.LEAVES)
                            && ++count >= 3) return true;
                }
            }
        }
        return false;
    }

    private JsonObject door(BlockPos base, BlockState state) {
        JsonObject result = point(base);
        Direction.Axis normal = state.getValue(DoorBlock.FACING).getAxis();
        Direction.Axis lateral = normal == Direction.Axis.X ? Direction.Axis.Z : Direction.Axis.X;
        AABB panel = state.setValue(DoorBlock.OPEN, true).getCollisionShape(level, base).bounds();
        result.addProperty("axis", normal == Direction.Axis.X ? "x" : "z");
        result.addProperty("panelOffset", (panel.min(lateral) + panel.max(lateral) < 1 ? 1 : -1) * .09375);
        result.addProperty("wood", DoorBlock.isWoodenDoor(state));
        result.addProperty("open", state.getValue(DoorBlock.OPEN));
        boolean visible = false;
        for (double y : new double[]{1.4, .6}) {
            BlockHitResult hit = ray(Vec3.upFromBottomCenterOf(base, y));
            if (hit.getType() == HitResult.Type.MISS || hit.getBlockPos().equals(base)
                    || hit.getBlockPos().equals(base.above())) {
                visible = true;
                break;
            }
        }
        result.addProperty("visible", visible);
        return result;
    }

    private boolean passable(BlockState b) {
        return b.isAir() || Terrain.undergrowth(b)
                || b.is(BlockTags.SAPLINGS) || (b.is(BlockTags.FLOWERS) && !b.is(Blocks.WITHER_ROSE));
    }

    private boolean covered(BlockPos feet) {
        for (int i = 2; i <= 7; i++) {
            BlockPos p = feet.above(i);
            BlockState b = level.getBlockState(p);
            if (!b.is(BlockTags.LEAVES) && !b.getCollisionShape(level, p).isEmpty()) return true;
        }
        return false;
    }

    private record Cell(char code, double height) {}

    private Cell cell(BlockPos at, JsonArray doors, JsonArray steps, List<Entity> entities) {
        if (!loaded(at)) return null;
        for (int dy : FLOOR_OFFSETS) {
            BlockPos feet = at.above(dy);
            BlockState lower = level.getBlockState(feet);
            boolean doorway = lower.getBlock() instanceof DoorBlock
                    && lower.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER;
            if (doorway && Math.hypot(feet.getX()+.5-eye.x, feet.getZ()+.5-eye.z) <= 10)
                doors.add(door(feet, lower));
            if (doorway ? !DoorBlock.isWoodenDoor(lower)
                        : !passable(lower) || !passable(level.getBlockState(feet.above()))) continue;
            BlockPos floor = feet.below();
            BlockState under = level.getBlockState(floor);
            boolean stair = under.getBlock() instanceof StairBlock;
            if (stair && (under.getValue(StairBlock.HALF) != Half.BOTTOM
                    || under.getValue(StairBlock.SHAPE) != StairsShape.STRAIGHT)) continue;
            if (!under.getFluidState().isEmpty() || under.is(Blocks.MAGMA_BLOCK) || under.is(BlockTags.ICE)
                    || under.is(Blocks.POWDER_SNOW) || under.is(Blocks.SLIME_BLOCK)
                    || !(stair || under.is(Blocks.DIRT_PATH) || under.is(BlockTags.SLABS)
                         || under.isCollisionShapeFullBlock(level, floor))) continue;
            double height = floor.getY() + under.getCollisionShape(level, floor).max(Direction.Axis.Y);
            int x = feet.getX(), z = feet.getZ();
            for (Entity e : entities) {
                if (e.getBoundingBox().intersects(x, height, z, x+1, height+1.8, z+1)) return null;
            }
            if (stair) {
                JsonObject step = point(floor);
                step.addProperty("facing", under.getValue(StairBlock.FACING).getName());
                steps.add(step);
            }
            char code = doorway ? (lower.getValue(DoorBlock.OPEN) ? 'd' : 'D') : covered(feet) ? 'i' : '.';
            return new Cell(code, height);
        }
        return null;
    }

    private void near(JsonObject out) {
        BlockPos start = center.offset(-10, 0, -10);
        out.addProperty("x0", start.getX());
        out.addProperty("y0", start.getY());
        out.addProperty("z0", start.getZ());
        JsonArray terrain = new JsonArray(), heights = new JsonArray();
        JsonArray doors = new JsonArray(), steps = new JsonArray();
        List<Entity> entities = level.getEntities(player, new AABB(center).inflate(10, 3, 10), Entity::isPickable);
        for (int dz = 0; dz <= 20; dz++) {
            StringBuilder row = new StringBuilder(21);
            JsonArray y = new JsonArray(21);
            for (int dx = 0; dx <= 20; dx++) {
                Cell c = cell(start.offset(dx, 0, dz), doors, steps, entities);
                row.append(c == null ? '#' : c.code());
                if (c == null) y.add(JsonNull.INSTANCE);
                else y.add(c.height());
            }
            terrain.add(row.toString());
            heights.add(y);
        }
        out.add("doors", doors);
        out.add("terrain", terrain);
        out.add("heights", heights);
        out.add("steps", steps);
    }
}
