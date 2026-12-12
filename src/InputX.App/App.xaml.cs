using System.Windows;
using InputX.Core;

namespace InputX.App;

internal sealed class Clock : IClock
{
    public long Milliseconds => Environment.TickCount64;
}

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        bool localOnly = e.Args.Contains("--practice");
        var shell = new Shell(localOnly, new RecordingSink(), new Clock());
        MainWindow = shell;
        shell.Show();
    }
}
