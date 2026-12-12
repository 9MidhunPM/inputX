using InputX.Core;

namespace InputX.Core.Tests;

public class AccessTests
{
    private static readonly Tile Action = new("a_first","custom","Ring","bell",["do that","play bell"],new("F","tap",0),"manual",true);

    [Theory]
    [InlineData("DO   that")]
    [InlineData("Play Bell")]
    [InlineData("ring")]
    public void AliasOnlyProposes(string input) =>
        Assert.Equal(Action,Communication.Resolve(input,[Action]));

    [Fact]
    public void SilenceConflictsUnverifiedAndSubstringNeverInferAChoice()
    {
        Assert.Null(Communication.Resolve("",[Action]));
        Assert.Null(Communication.Resolve("Please ring twice",[Action]));
        Assert.Null(Communication.Resolve("ring",[Action,Action with {Id="a_other"}]));
        Assert.Null(Communication.Resolve("do that",[Action with {Verified=false}]));
    }

    [Fact]
    public void AVisiblePromptNeedsBothTheVerbAndTheMatchingCode()
    {
        var row=new RowDraft("Ring","F","Ring [F]","visible");
        Assert.Equal(Action,Communication.Prompt(row,[Action]));
        Assert.Null(Communication.Prompt(row with {BindingText="S"},[Action]));
        Assert.Null(Communication.Prompt(row with {Label="Other"},[Action]));
        Assert.Null(Communication.Prompt(row with {Status="ambiguous"},[Action]));
    }

    [Fact]
    public void ScanningRepeatsButOnlyANewPressChooses()
    {
        var scan=new ScanCycle<string>();
        scan.Set(["one","two","stop"]);
        Assert.Equal("one",scan.Current);
        for(int i=0;i<4;i++)scan.Tick();
        Assert.Equal("two",scan.Press());
        Assert.Null(scan.Press());
        scan.Tick();
        Assert.Equal("two",scan.Current);
        scan.Release();
        scan.Tick();
        Assert.Equal("stop",scan.Current);
        scan.Set([]);
        Assert.Null(scan.Press());
    }

    [Fact]
    public void SpeechRequiresAFreshExplicitResponseWithNoNarrationFeedback()
    {
        var input=new SpeechGate();
        var old=input.Listen(false);
        Assert.False(input.Accept(old,new("Confirm",0.95f),true));
        var fresh=input.Listen(false);
        Assert.False(input.Accept(old,new("Confirm",0.98f),false));
        Assert.True(input.Accept(fresh,new("Confirm",0.98f),false));
        Assert.False(input.Accept(fresh,new("Confirm",0.98f),false));
        Assert.False(input.Accept(input.Listen(true),new("Ring",0.99f),false));
        Assert.False(input.Accept(input.Listen(false),new("Ring",0.1f),false));
        var interrupted=input.Listen(false);
        input.Cancel();
        Assert.False(input.Accept(interrupted,new("Ring",0.99f),false));
    }
}
