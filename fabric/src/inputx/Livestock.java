package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.GameType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** Rendered animals for guidance. Tracking never authorizes an interaction. */
final class Livestock {
    private Livestock() {}

    private record Candidate(Mob mob, JsonObject data, double distance, double angle) {}

    static void add(Minecraft mc, JsonObject out) {
        var result = new JsonArray();
        out.add("visibleLivestock", result);
        var camera = mc.gameRenderer.mainCamera();
        if (!camera.isInitialized() || camera.isDetached() || camera.entity() != mc.player) return;
        var frame = new Visible(mc,out);
        var groups = new ArrayList<ArrayList<Candidate>>();
        for (int i = 0; i < 4; i++) groups.add(new ArrayList<>());
        for (var entity : mc.level.entitiesForRendering()) {
            if (!(entity instanceof Mob mob)) continue;
            var type = mob.getType();
            int group = type == EntityTypes.SHEEP ? 0 : type == EntityTypes.COW ? 1
                      : type == EntityTypes.PIG ? 2 : type == EntityTypes.CHICKEN ? 3 : -1;
            if (group < 0 || !mob.isAlive() || !camera.getCullFrustum().isVisible(mob.getBoundingBox())) continue;
            var item = observe(mc,frame,mob,false);
            if (item != null) groups.get(group).add(item);
        }
        // Bound the 64 KiB socket reply *after* checking sight, independently
        // per species. Preserve both the nearest and best aligned animals.
        for (var group : groups) {
            var chosen = new LinkedHashSet<Candidate>();
            group.sort(Comparator.comparingDouble(Candidate::angle));
            chosen.addAll(group.subList(0,Math.min(12,group.size())));
            group.sort(Comparator.comparingDouble(Candidate::distance));
            chosen.addAll(group.subList(0,Math.min(12,group.size())));
            for (var item : chosen) {
                result.add(item.data());
                Animal.pin.offer(item.mob.getId(), item.mob);
            }
        }
    }

    /** The active pin can leave the camera frustum. It still needs a clear
     * ray and loaded terrain from the player to this exact mob every tick. */
    static JsonObject pinned(Minecraft mc, JsonObject out, Mob mob) {
        var camera = mc.gameRenderer.mainCamera();
        if (!camera.isInitialized() || camera.isDetached() || camera.entity() != mc.player) return null;
        var item = observe(mc, new Visible(mc,out), mob, true);
        return item == null ? null : item.data;
    }

    private static Candidate observe(Minecraft mc, Visible frame, Mob mob, boolean pinned) {
        var from = mc.gameRenderer.mainCamera().position();
        int radius = Visible.range(mc);
        var body = mob.getBoundingBox();
        if (mob.isRemoved() || mob.isInvisibleTo(mc.player) || !mob.shouldRender(from.x,from.y,from.z)
                || body.distanceToSqr(frame.eye) > (double)radius*radius || !frame.loaded(body.getCenter()))
            return null;
        Vec3 aim = sightline(body, mob.getEyePosition(), pinned, frame::inFrame,
                point -> frame.eye.distanceToSqr(point) <= (double)radius*radius
                        && clear(mc,mob,frame.eye,point)
                        && (frame.eye.equals(from) || clear(mc,mob,from,point)));
        if (aim == null) return null;
        var direction = mc.player.getViewVector(1);
        JsonObject data = Animal.describe(mob);
        data.addProperty("aimX",aim.x);
        data.addProperty("aimY",aim.y);
        data.addProperty("aimZ",aim.z);
        data.addProperty("eligible", mc.player.gameMode() == GameType.SURVIVAL
                && Animal.eligible(mc,mob) && mob.isAlive() && mob.isAttackable() && mob.isPickable());
        boolean hit = mc.hitResult instanceof EntityHitResult ray && ray.getEntity() == mob
                && mc.player.isWithinEntityInteractionRange(mob,0);
        Vec3 projected = body.clip(frame.eye,frame.eye.add(direction.scale(radius))).orElse(null);
        boolean pointed = hit || projected != null && clear(mc,mob,frame.eye,projected);
        data.addProperty("hit",hit);
        data.addProperty("pointed",pointed);
        Vec3 offset = aim.subtract(frame.eye);
        return new Candidate(mob,data,mc.player.distanceToSqr(mob),
                hit ? -3 : pointed ? -2 : -direction.dot(offset.normalize()));
    }

    static Vec3 sightline(AABB body, Vec3 eyes, boolean pinned, Predicate<Vec3> inFrame, Predicate<Vec3> clear) {
        Vec3 center = body.getCenter();
        // Test the torso, head and sides separately. A near ridge can
        // cover the center even while the top of the sheep is visible.
        for (int i = 0; i < 7; i++) {
            Vec3 point = switch (i) {
                case 0 -> center;
                case 1 -> eyes;
                case 2 -> center.add(0,-.28*body.getYsize(),0);
                default -> center.add(((i&1)==0 ? .34 : -.34)*body.getXsize(),
                        .27*body.getYsize(), ((i&2)==0 ? .34 : -.34)*body.getZsize());
            };
            if ((pinned || inFrame.test(point)) && clear.test(point)) return point;
        }
        return null;
    }

    private static boolean clear(Minecraft mc, Mob mob, Vec3 eye, Vec3 point) {
        Vec3 surface = mob.getBoundingBox().clip(eye,point).orElse(point);
        if (mc.level.clip(new ClipContext(eye,surface,ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,mc.player)).getType() != HitResult.Type.MISS) return false;
        return mc.level.getEntities(mc.player, new AABB(eye,surface).inflate(.05),
                other -> other != mob && other.isPickable()
                    && (other.getBoundingBox().contains(eye)
                        || other.getBoundingBox().clip(eye,surface).isPresent())).isEmpty();
    }
}
