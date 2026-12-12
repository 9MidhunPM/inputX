using System.Windows;
using InputX.Core;
using InputX.AI;
using InputX.Windows;
using System.Net.Http;

namespace InputX.App;

internal sealed class Clock : IClock
{
    public long Milliseconds => Environment.TickCount64;
}

public partial class App : Application
{
    private HttpClient? http;
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        bool localOnly = e.Args.Contains("--practice");
        var clock = new Clock();
        var targets = new Targets();
        LunaPlanner? planner = null;
        if (!localOnly)
        {
            http = new HttpClient(new HttpClientHandler { AllowAutoRedirect=false, UseCookies=false });
            planner = new(http, clock, LocalCredential.Resolve);
        }
        var shell = new Shell(localOnly, new RecordingSink(), clock, targets, new WindowFrames(targets,clock), planner);
        MainWindow = shell;
        if (localOnly || e.Args.Contains("--access")) shell.Show();
        else shell.OpenCommands();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        http?.Dispose();
        base.OnExit(e);
    }
}
