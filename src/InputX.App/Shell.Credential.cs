using InputX.Windows;
using System.Windows;
using System.Windows.Controls;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell
{
    private void CredentialPage()
    {
        if (practiceOnly || planner==null) return;
        CancelMedia();
        back=()=>ShowPage("Access");
        var prompt=Named(new PasswordBox { MaxLength=1280,MinHeight=56,FontSize=18,Padding=new(14),Margin=new(6),
            VerticalContentAlignment=VerticalAlignment.Center }, "Personal OpenAI API key");
        bool stored=LocalCredential.Stored;
        void Save()
        {
            using var secret=prompt.SecurePassword;
            prompt.Clear();
            if (!LocalCredential.Save(secret)) { Tell("Unable to save. Check the entry and Windows credentials."); return; }
            ShowPage(ControlsTitle);
            Tell("Saved in Windows Credential Manager. Nothing sent.");
        }
        void Remove()
        {
            bool success=LocalCredential.Forget();
            prompt.Clear();
            CredentialPage();
            Tell(success ? "Removed local credential." : "Could not remove. Check Windows credentials.");
        }
        var options=Row(Btn(stored ? "Replace on this PC" : "Save on this PC",Save,"check",Tone.Primary),
            Btn("Cancel",()=>ShowPage(ControlsTitle),"back"));
        if (stored) options.Children.Add(Btn("Forget saved key",Remove,"close"));
        Page("Personal cloud access","Optional for consenting adults. Manual controls always work offline.",
            Card(Stack(Text(stored ? "A credential is saved in Windows." : "Use your own account in this private prototype.",20,Ink,true),
                Text("Play asks before enabling visual commands for a session. Each can share up to five game views, your command and action labels. Other requests have individual previews. API charges may apply. No microphone recordings are sent."),
                Labeled("OpenAI API key",prompt),options)),
            Text("Windows Credential Manager stores this locally as InputX/OpenAI. A process environment key takes precedence. Practice mode stays offline.",16,Muted));
    }
}
