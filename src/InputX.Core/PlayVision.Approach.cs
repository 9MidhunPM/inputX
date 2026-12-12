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
                    return walked>0 && growth>=1.045 && Aligned ?
                        $"Stopped near {plan.Target}. Check the view." : "It already looks close. Stopped.";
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
                int pulse=lastRate switch
                {
                    >=.18=>Math.Min(110,limit),
                    >=.105=>Math.Min(155,limit),
                    _=>limit
                };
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
                decision=await Decide();
                stepsSinceCheck=0;
                growthSinceCheck=1;
            }
        }
    }
}
