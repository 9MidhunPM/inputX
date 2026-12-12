namespace InputX.Core;

public sealed partial class PlayVision
{
    private sealed partial class Route
    {
        private async Task<string> Approach(VisualDecision decision)
        {
            if (owner.Forward is not { } forward) return "Choose a verified forward control first.";
            int limit=Math.Min(240,forward.Binding.DurationMs);
            int walked=0,stepsSinceCheck=0;
            double growth=1,growthSinceCheck=1,lastRate=0;
            while (true)
            {
                owner.Check(token);
                if (decision.Near>=.73)
                {
                    await owner.Show("Stopped. Check the distance.",view,plan,token);
                    if (walked==0 || growth<1.045 || !Aligned || decision.Side!="center" ||
                        decision.Next!="stop" || decision.NextConfidence<.65)
                        return "Stopped. I couldn’t confirm the distance.";
                    if (plan.After!="none") return await Finish(decision,forward);
                    return $"Stopped near {plan.Target}. Check the view.";
                }
                Require(decision.Blocked<.32 && decision.Next!="stop" && decision.NextConfidence>=.56,
                    "The way ahead looks blocked or unclear. Stopped.");
                if (!Aligned)
                {
                    await Face(decision);
                    decision=await Decide();
                    stepsSinceCheck=0;
                    growthSinceCheck=1;
                    continue;
                }

                Require(decision.Side=="center" && decision.Next=="advance" && decision.Near<.56,
                    "I can’t verify clear ground. Stopped.");
                Require(walked<16 && checkpoints<4,"Reached the movement limit. Check the distance.");
                // Target about 12% growth per pulse, based on observed motion at this sensitivity.
                int pulse=lastRate<=.12 ? limit : Math.Clamp((int)(limit*.12/lastRate),100,limit);
                await Step(new(forward.Id,null,pulse),"Moving closer…");
                var moved=await Observe(true);
                walked++;
                stepsSinceCheck++;
                // Expansion is relative evidence, never an estimate of distance in world units.
                Require(moved.Scale>=1.008 && Math.Abs(moved.Y)<.095,
                    "No clear forward progress. Stopped.");
                growth*=moved.Scale;
                growthSinceCheck*=moved.Scale;
                lastRate=(moved.Scale-1)*limit/pulse;
                Require(growth<5,"Reached the visual scale limit. Stopped.");

                // Each iteration requires a new local match. Reassess remotely only at material changes.
                bool check=!Aligned || stepsSinceCheck>=4 || growthSinceCheck>=1.58 || moved.Scale>1.2 ||
                    (plan.Box.Bottom>.91 && growthSinceCheck>=1.25);
                if (!check) continue;
                // A small, well-tracked drift after calibration needs at most one local nudge.
                // Recheck the corrected view with Decisions before authorising any more walking.
                if (!Aligned && camera.Calibrated && Math.Abs(Offset)<=.06 && moved.Inliers>=6 &&
                    Math.Abs(moved.Y)<=.055 && moved.Scale<=1.2)
                    await AlignAxis(camera,false,singleCorrection:true);
                decision=await Decide();
                stepsSinceCheck=0;
                growthSinceCheck=1;
            }
        }

        // Only one final action. The last checkpoint has independently checked the
        // requested follow-up, and Recheck has compared it with a fresh local view.
        private async Task<string> Finish(VisualDecision decision,Tile forward)
        {
            const string uncertain="Stopped. I couldn’t verify the final action.";
            Require(decision.Ready>=.9 && decision.Side=="center" && decision.SideConfidence>=.8 &&
                decision.Visible>=.9 && decision.Near>=.82 && decision.Next=="stop" &&
                decision.NextConfidence>=.65,uncertain);
            if (plan.After=="look_up")
            {
                await Step(new(null,new(0,-GameCommands.CameraUnit)),"Looking up…");
                var movement=await Observe(false);
                Require(movement.Y>.002 && Math.Abs(movement.X)<.02,uncertain);
                await owner.Show("Checking the view…",view,plan,token);
                return "Camera tilted up. Stopped.";
            }
            Require(plan.Box is {Left:<.5,Right:>.5,Top:<.5,Bottom:>.5},uncertain);
            if (plan.After=="interact" && owner.Interaction is { } use)
            {
                await Step(new(use.Id),"Interacting…");
                using var next=await owner.Capture(token);
                return Scene.SameView(view,next,plan,owner.Now)
                    ? "Sent one interaction. No clear visual change."
                    : "Sent one interaction. The view changed. Check the result.";
            }
            Require(plan.After=="enter" && decision.Blocked<.18,uncertain);
            await Step(new(forward.Id,null,Math.Min(200,forward.Binding.DurationMs)),"Stepping through the opening…");
            using var post=await owner.Capture(token);
            return Scene.SameView(view,post,plan,owner.Now) ? "No clear movement. Stopped." :
                "One step through the opening requested. Check your position.";
        }
    }
}
