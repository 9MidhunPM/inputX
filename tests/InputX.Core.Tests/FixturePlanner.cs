using InputX.Core;

namespace InputX.Core.Tests;

internal sealed class FixturePlanner(Func<Payload,Answer> resolve) : IPlanner
{
    public Task<Answer> PlanAsync(Payload reviewed, CancellationToken token) =>
        Task.FromResult(token.IsCancellationRequested ? new(Problem.Cancelled) :
            !reviewed.TakeConsent() ? new(Problem.Consent) : resolve(reviewed));
}
