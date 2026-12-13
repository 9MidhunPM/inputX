package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.function.BiConsumer;
import java.util.function.Predicate;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/** One first-person frame. Candidate blocks come only from loaded client chunks.
 * A palette match or a frustum intersection alone never establishes sight. */
final class Visible {
    static final int MAX_TRUNK = 48;
    private static final double[] LOW = {1.5, .5, 2.25, 1.15, .75, .25, 1.9};
    private final Minecraft mc;
    private final Camera camera;
    private final int radius;
    final Vec3 eye;
    final CollisionContext context;

    static int range(Minecraft mc) {
        return mc.options.getEffectiveRenderDistance() * 16;
    }

    Visible(Minecraft mc, JsonObject result) {
        this.mc = mc;
        camera = mc.gameRenderer.mainCamera();
        eye = mc.player.getEyePosition();
        context = CollisionContext.of(mc.player);
        radius = range(mc);
        result.addProperty("renderDistance", radius);
    }

    void scan(Predicate<BlockState> candidate, int height, BiConsumer<BlockPos, BlockState> check) {
        if (!camera.isInitialized() || camera.isDetached() || camera.entity() != mc.player) return;
        var level = mc.level;
        BlockPos origin = BlockPos.containing(eye);
        // A trunk base can be below the frame even when its top is on screen.
        for (int x = (origin.getX()-radius)>>4; x <= (origin.getX()+radius)>>4; x++) {
            for (int z = (origin.getZ()-radius)>>4; z <= (origin.getZ()+radius)>>4; z++) {
                var chunk = level.getChunkSource().getChunkNow(x,z);
                if (chunk == null) continue;
                var sections = chunk.getSections();
                for (int i = 0; i < sections.length; i++) {
                    var section = sections[i];
                    if (section.hasOnlyAir()) continue;
                    int y = level.getSectionYFromSectionIndex(i)*16;
                    AABB bounds = new AABB(x*16,y,z*16,x*16+16,y+16+height,z*16+16);
                    if (bounds.distanceToSqr(eye) > radius*radius
                            || !camera.getCullFrustum().isVisible(bounds) || !section.maybeHas(candidate))
                        continue;
                    for (int dy = 0; dy < 16; dy++) for (int dz = 0; dz < 16; dz++) {
                        for (int dx = 0; dx < 16; dx++) {
                            var state = section.getBlockState(dx,dy,dz);
                            if (!candidate.test(state)) continue;
                            if (dy > 0 && state.is(BlockTags.LOGS)
                                    && section.getBlockState(dx,dy-1,dz).is(BlockTags.LOGS)) continue;
                            check.accept(new BlockPos(x*16+dx, y+dy, z*16+dz), state);
                        }
                    }
                }
            }
        }
    }

    boolean inFrame(Vec3 target) {
        return eye.distanceToSqr(target) <= radius*radius
                && camera.getCullFrustum().pointInFrustum(target.x,target.y,target.z);
    }

    boolean loaded(Vec3 surface) {
        // A missing intermediate chunk would otherwise look like clear air.
        var end = BlockPos.containing(surface);
        var origin = BlockPos.containing(eye);
        for (int x = Math.min(origin.getX(),end.getX())>>4; x <= Math.max(origin.getX(),end.getX())>>4; x++)
            for (int z = Math.min(origin.getZ(),end.getZ())>>4; z <= Math.max(origin.getZ(),end.getZ())>>4; z++)
                if (mc.level.getChunkSource().getChunkNow(x,z) == null) return false;
        return true;
    }

    boolean obstructed(Vec3 surface) {
        return !loaded(surface) || blocked(eye,surface)
               || !camera.position().equals(eye) && blocked(camera.position(),surface);
    }

    private boolean blocked(Vec3 from, Vec3 surface) {
        if (!from.equals(eye)) {
            // The render camera may be a partial tick behind the player.
            Vec3 end = from.lerp(surface, .99999);
            if (mc.level.clip(new ClipContext(from, end, ClipContext.Block.OUTLINE,
                    ClipContext.Fluid.ANY, context)).getType() != HitResult.Type.MISS) return true;
        }
        return !mc.level.getEntities(mc.player, new AABB(from,surface).inflate(.05),
                e -> e.isPickable() && (e.getBoundingBox().contains(from)
                || e.getBoundingBox().clip(from,surface).isPresent())).isEmpty();
    }

    record Match(double angle, double distance, double baseDistance, JsonObject data) {
        String trunk() {
            return data.has("id") ? data.get("id").getAsString() : "";
        }
    }
    private final ArrayList<Match> matches = new ArrayList<>();

    void add(JsonObject data, Vec3 target) {
        add(data,target,Double.POSITIVE_INFINITY);
    }

    void add(JsonObject data, Vec3 target, double baseDistance) {
        Vec3 offset = target.subtract(camera.position());
        var forward = camera.forwardVector();
        double along = offset.x*forward.x() + offset.y*forward.y() + offset.z*forward.z();
        matches.add(new Match(-along/offset.length(), offset.lengthSqr(), baseDistance, data));
    }

    JsonArray results() {
        return results(matches);
    }

    static JsonArray results(List<Match> matches) {
        var centered = Comparator.comparingDouble(Match::angle).thenComparingDouble(Match::distance);
        if (matches.size() > 160) {
            // A dense stand of oak must not evict the only birch. Preserve
            // the nearest trunks, their ties and the best aim for each log ID.
            // Landmarks lack a finite base distance and retain angle ordering.
            var nearest = new HashMap<String,Double>();
            var aimed = new HashMap<String,Match>();
            for (var m : matches) {
                if (!Double.isFinite(m.baseDistance)) continue;
                nearest.merge(m.trunk(),m.baseDistance,Math::min);
                aimed.merge(m.trunk(),m,(a,b) -> centered.compare(a,b) <= 0 ? a : b);
            }
            matches.sort(Comparator.comparingDouble((Match m) -> {
                if (m.baseDistance <= nearest.getOrDefault(m.trunk(),-1.)+.05) return m.baseDistance;
                return m == aimed.get(m.trunk()) ? Double.MAX_VALUE : Double.POSITIVE_INFINITY;
            }).thenComparing(centered));
            matches = matches.subList(0,160);
        }
        matches.sort(centered);
        JsonArray out = new JsonArray();
        for (var match : matches) out.add(match.data);
        return out;
    }

    static int height(BlockGetter level, BlockPos base) {
        var state = level.getBlockState(base);
        if (!state.is(BlockTags.LOGS)) return 0;
        int height = 1;
        while (height < MAX_TRUNK && level.getBlockState(base.above(height)).is(state.getBlock())) height++;
        return height;
    }

    // A crown hit needs an uninterrupted chain of matching natural leaves
    // to this log column, not merely another tree in front of it.
    private static boolean attached(BlockGetter level, BlockPos base, int height, BlockPos leaf) {
        int dx = base.getX()-leaf.getX(), dz = base.getZ()-leaf.getZ();
        int dy = leaf.getY()-base.getY();
        int above = Math.max(0, dy-height+1);
        int distance = Math.abs(dx)+Math.abs(dz)+above;
        if (distance == 0) return dy >= 0;
        if (dy < Math.min(2,height-1) || distance > 5 || above > 3) return false;
        var state = level.getBlockState(leaf);
        if (!state.is(BlockTags.LEAVES) || state.getValueOrElse(LeavesBlock.PERSISTENT,false)
                || state.getValueOrElse(LeavesBlock.DISTANCE,distance) != distance) return false;
        String leafType = Observe.block(state).replace("_leaves", "");
        String expected = (leafType.endsWith("azalea") ? "oak" : leafType) + "_log";
        if (!expected.equals(Observe.block(level.getBlockState(base)))) return false;
        return dx != 0 && attached(level,base,height,leaf.offset(Integer.signum(dx),0,0))
                || dz != 0 && attached(level,base,height,leaf.offset(0,0,Integer.signum(dz)))
                || above > 0 && attached(level,base,height,leaf.below());
    }

    static Vec3 treeAim(BlockGetter level, BlockPos base, Vec3 eye, CollisionContext context,
                        Predicate<Vec3> obstructed) {
        return treeAim(level,base,eye,context,obstructed,height(level,base),p -> true);
    }

    // The visible patch may be a corner of the leaf. Keep the aim inside the
    // exact first block touched, never the center of a block behind a ridge.
    private static Vec3 leafAim(BlockGetter level, BlockPos base, int height, Vec3 eye, Vec3 target,
                                CollisionContext context, Predicate<Vec3> obstructed, Predicate<Vec3> inFrame) {
        var hit = level.clip(new ClipContext(eye,target,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,context));
        BlockPos p = hit.getBlockPos();
        if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()
                || !level.getBlockState(p).is(BlockTags.LEAVES) || !attached(level,base,height,p)) return null;
        Vec3 aim = BlockPos.containing(target).equals(p) ? target : hit.getLocation().lerp(target,.0001);
        if (!BlockPos.containing(aim).equals(p) || !inFrame.test(aim) || obstructed.test(hit.getLocation()))
            return null;
        return aim;
    }

    private static Vec3 rim(BlockGetter level, BlockPos base, int height, Vec3 eye,
                            CollisionContext context, Predicate<Vec3> obstructed, Predicate<Vec3> inFrame) {
        Vec3 top = Vec3.upFromBottomCenterOf(base,height);
        double dx = eye.x-top.x, dz = eye.z-top.z, distance = Math.hypot(dx,dz);
        if (distance > 32) {
            // A dense forest can have hundreds of distant trunks. Probe the
            // silhouette directly instead of enumerating their leaf blocks.
            for (int side : new int[]{0,1,-1,2,-2,3,-3}) {
                double offset = side / distance;
                Vec3 target = top.add(-dz*offset, 2.9 - Math.abs(side)*1.5, dx*offset);
                if (!inFrame.test(target)) continue;
                Vec3 aim = leafAim(level,base,height,eye,target,context,obstructed,inFrame);
                if (aim != null) return aim;
            }
            return null;
        }
        // Search the highest leaves first, then the outer branches. Try
        // points just below the snow layer when the leaf center is hidden.
        for (int y = height+2; y >= Math.max(1,height-6); y--) {
            for (int x = -3; x <= 3; x++) for (int z = -3; z <= 3; z++) {
                BlockPos p = base.offset(x,y,z);
                if (!level.getBlockState(p).is(BlockTags.LEAVES) || !attached(level,base,height,p)) continue;
                Vec3 center = Vec3.atCenterOf(p);
                for (int corner = -1; corner < 4; corner++) {
                    Vec3 target = corner < 0 ? center : center.add((corner&1)==0 ? -.41 : .41,
                            .41, (corner&2)==0 ? -.41 : .41);
                    if (!inFrame.test(target)) continue;
                    Vec3 aim = leafAim(level,base,height,eye,target,context,obstructed,inFrame);
                    if (aim != null) return aim;
                }
            }
        }
        return null;
    }

    static Vec3 treeAim(BlockGetter level, BlockPos base, Vec3 eye, CollisionContext context,
                        Predicate<Vec3> obstructed, int height, Predicate<Vec3> inFrame) {
        if (height <= 0) return null;
        Vec3 crown = null;
        Vec3 low = Vec3.upFromBottomCenterOf(base,.25);
        Vec3 high = Vec3.upFromBottomCenterOf(base,height+1.5);
        for (int i = 0; i < LOW.length + height + (height >= 4 ? 1 : 0); i++) {
            // First try reachable bark. Also sample every upper log on steep
            // slopes or where a snowbank or low ridge hides the base.
            double dy = i < LOW.length ? LOW[i] : i == LOW.length + height ? height-.09 : i - LOW.length + 2.5;
            Vec3 target = Vec3.upFromBottomCenterOf(base,dy);
            if (!inFrame.test(target)) continue;
            var hit = level.clip(new ClipContext(eye,target,ClipContext.Block.OUTLINE,
                                                 ClipContext.Fluid.ANY,context));
            if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()) continue;
            BlockPos p = hit.getBlockPos();
            int y = p.getY()-base.getY();
            if (p.getX() == base.getX() && p.getZ() == base.getZ() && y >= 0 && y < height) {
                if (dy < height && !obstructed.test(hit.getLocation())) return target;
                continue;
            }
            var state = level.getBlockState(p);
            if (crown == null && state.is(BlockTags.LEAVES) && attached(level,base,height,p)) {
                crown = leafAim(level,base,height,eye,Vec3.atCenterOf(p),context,obstructed,inFrame);
                if (crown == null) crown = leafAim(level,base,height,eye,target,context,obstructed,inFrame);
            }
            // The rays form a triangle. If the same solid block cuts both
            // edges, no intermediate ray can get past it in a dense forest.
            if (state.isCollisionShapeFullBlock(level,p)) {
                var obstacle = new AABB(p);
                if (obstacle.clip(eye,low).isPresent() && obstacle.clip(eye,high).isPresent()) break;
            }
        }
        return crown != null ? crown : rim(level,base,height,eye,context,obstructed,inFrame);
    }
}
