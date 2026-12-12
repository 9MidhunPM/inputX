using System.Text.Json;
using InputX.Core;

namespace InputX.AI.Tests;

public sealed class VisionTests
{
    private const string Locate = """
        {"kind":"approach","target":"the upright stone","evidence":"Single stone on open ground",
         "confidence":0.93,"box":{"left":0.53,"top":0.2,"right":0.64,"bottom":0.75},
         "anchor":{"u":0.59,"v":0.46},"action_id":"","after":"none"}
        """;
    private static readonly byte[] Image = [137,80,78,71,13,10,26,10];
    private static readonly Tile Approved=new("a_main","forward","Advance","forward",["private alias"],new("J","hold",230),"manual",true);
    private static Payload Request(Analysis analysis) => new(analysis,analysis==Analysis.Navigate?[Approved]:[],
        "Walk to the upright stone","",[..Image],analysis==Analysis.Decide ? new(.58,.46) : null);

    private sealed class Time : IClock { public long Milliseconds => 100; }
    private sealed class Network(string reply) : HttpMessageHandler
    {
        public Uri? Url;
        public string Body = "";
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage message,CancellationToken token)
        {
            Url=message.RequestUri;
            Body=await message.Content!.ReadAsStringAsync(token);
            return new(System.Net.HttpStatusCode.OK) {Content=new StringContent(reply)};
        }
    }

    [Fact]
    public async Task VisionRequestIsSingleUseWithNoBindingsOrUserAliases()
    {
        var network=new Network(PlannerTests.Envelope(Locate));
        var model=new LunaPlanner(new(network),new Time(),()=>Guid.NewGuid().ToString("N"));
        var payload=Request(Analysis.Navigate);
        Assert.Equal(Problem.Consent,(await model.PlanAsync(payload,default)).Problem);
        var result=await model.PlanAsync(payload.Approve(),default);
        Assert.Equal(Problem.None,result.Problem);
        Assert.Equal("approach",result.Plan!.Kind);
        Assert.Equal(.59,result.Plan.Anchor.U);
        Assert.Equal("https://api.openai.com/v1/responses",network.Url?.ToString());
        using var body=JsonDocument.Parse(network.Body);
        var root=body.RootElement;
        Assert.Equal("gpt-6-luna",root.GetProperty("model").GetString());
        Assert.False(root.GetProperty("store").GetBoolean());
        Assert.True(root.GetProperty("text").GetProperty("format").GetProperty("strict").GetBoolean());
        Assert.Contains("inputx_navigation",network.Body);
        Assert.Contains("input_image",network.Body);
        Assert.Contains("a_main",payload.Text);
        Assert.DoesNotContain("private alias",payload.Text);
        Assert.DoesNotContain("binding",payload.Text);
        Assert.DoesNotContain("\"J\"",payload.Text);
        Assert.Equal(Problem.Consent,(await model.PlanAsync(payload.Approve(),default)).Problem);
    }

    [Theory]
    [InlineData("0.53","-0.1")]
    [InlineData("0.53","0.65")]
    [InlineData("0.59","0.1")]
    [InlineData("0.59","1.09")]
    [InlineData("0.93","1.2")]
    [InlineData("approach","SendInput")]
    [InlineData("none","press_key")]
    [InlineData("\"action_id\":\"\"","\"action_id\":\"a_main\"")]
    [InlineData("\"kind\":","\"key\":\"J\",\"kind\":")]
    public void InvalidPlansCannotGrantMovement(string from,string to) =>
        Assert.Throws<InvalidDataException>(()=>Drafts.Navigate(Locate.Replace(from,to),["a_main"]));

    private static string Decision() => JsonSerializer.Serialize(new
    {
        model="gpt-6-luna", usage=new {total_tokens=55}, answers=new object[]
        {
            new {name="visible",type="predicate",probability=.99},
            new {name="side",type="choice",choice="right",confidence=.94,probabilities=new[]{
                new {value="left",probability=.01},new {value="center",probability=.02},
                new {value="right",probability=.96},new {value="unclear",probability=.01}}},
            new {name="near",type="predicate",probability=.1},
            new {name="blocked",type="predicate",probability=.05},
            new {name="next",type="choice",choice="turn_right",confidence=.95,probabilities=new[]{
                new {value="turn_left",probability=.01},new {value="turn_right",probability=.97},
                new {value="advance",probability=.01},new {value="stop",probability=.01}}}
        }
    });

    [Fact]
    public async Task DecisionChecksAreTypedImageQuestionsAndUseSharedBudget()
    {
        var network=new Network(Decision());
        var model=new LunaPlanner(new(network),new Time(),()=>Guid.NewGuid().ToString("N"));
        var answer=await model.PlanAsync(Request(Analysis.Decide).Approve(),default);
        Assert.Equal(Problem.None,answer.Problem);
        Assert.Equal("https://api.openai.com/v1/decisions",network.Url?.ToString());
        Assert.Equal("right",answer.Decision?.Side);
        Assert.Equal("turn_right",answer.Decision?.Next);
        Assert.Equal(55,model.Tokens);
        Assert.Equal(1,model.Calls);
        using var body=JsonDocument.Parse(network.Body);
        var root=body.RootElement;
        Assert.Equal("gpt-6-luna",root.GetProperty("model").GetString());
        Assert.False(root.TryGetProperty("tools",out _));
        Assert.Contains("input_image",network.Body);
        Assert.DoesNotContain("a_main",network.Body);
        Assert.Equal(5,root.GetProperty("questions").GetArrayLength());
    }

    [Theory]
    [InlineData("look_up")]
    [InlineData("look_down")]
    [InlineData("centered")]
    public async Task FacingNeverOffersAdvanceAndApproachNeverRequestsPitch(string choice)
    {
        string[] options=["turn_left","turn_right","look_up","look_down","centered","stop"];
        var scores=options.Select(value=>new {value,probability=value==choice?.95:.01});
        var json=System.Text.Json.Nodes.JsonNode.Parse(Decision())!;
        json["answers"]![4]!["choice"]=choice;
        json["answers"]![4]!["probabilities"]=JsonSerializer.SerializeToNode(scores);
        var network=new Network(json.ToJsonString());
        var api=new LunaPlanner(new(network),new Time(),()=>Guid.NewGuid().ToString("N"));
        var payload=new Payload(Analysis.Decide,[],"subject","",[..Image],new(.5,.31),facing:true);
        var result=await api.PlanAsync(payload.Approve(),default);
        Assert.Equal(choice,result.Decision?.Next);
        Assert.Contains("look_up",network.Body);
        Assert.DoesNotContain("\"advance\"",network.Body);
        Assert.Equal(Problem.Invalid,(await api.PlanAsync(Request(Analysis.Decide).Approve(),default)).Problem);
    }

    [Theory]
    [InlineData("interact")]
    [InlineData("enter")]
    [InlineData("look_up")]
    public async Task ASecondActionNeedsIndependentVisualEvidenceInTheSameRequest(string after)
    {
        Payload Check()=>new Payload(Analysis.Decide,[],"the opening","",[..Image],new(.5,.5),after).Approve();
        var network=new Network(Decision());
        var model=new LunaPlanner(new(network),new Time(),()=>Guid.NewGuid().ToString("N"));
        Assert.Equal(Problem.Invalid,(await model.PlanAsync(Check(),default)).Problem);
        using var body=JsonDocument.Parse(network.Body);
        var questions=body.RootElement.GetProperty("questions");
        Assert.Equal(6,questions.GetArrayLength());
        Assert.Equal("ready",questions[5].GetProperty("name").GetString());
        string withReady=Decision().Replace("\"answers\":[","\"answers\":[{\"name\":\"ready\",\"type\":\"predicate\",\"probability\":0.91},");
        var checkedModel=new LunaPlanner(new(new Network(withReady)),new Time(),()=>Guid.NewGuid().ToString("N"));
        Assert.Equal(.91,(await checkedModel.PlanAsync(Check(),default)).Decision?.Ready);
    }

    [Fact]
    public void OnlyFixedFollowUpsAreAllowedInVisualChecks()
    {
        Assert.Throws<InvalidDataException>(()=>new Payload(Analysis.Decide,[],"subject","",[..Image],new(.5,.5),"press"));
        Assert.Throws<InvalidDataException>(()=>new Payload(Analysis.Navigate,[],"subject","",[..Image],null,"enter"));
    }

    [Theory]
    [InlineData("visible","near")]
    [InlineData("predicate","refusal")]
    [InlineData("0.99","1.4")]
    [InlineData("turn_right","type_key")]
    [InlineData("0.96","0.06")]
    [InlineData("0.95","-0.1")]
    [InlineData("\"choice\":\"right\"","\"choice\":\"left\"")]
    public async Task RejectMissingDuplicateOrContradictoryAnswers(string from,string to)
    {
        var network=new Network(Decision().Replace(from,to));
        var model=new LunaPlanner(new(network),new Time(),()=>Guid.NewGuid().ToString("N"));
        var result=await model.PlanAsync(Request(Analysis.Decide).Approve(),default);
        Assert.Equal(Problem.Invalid,result.Problem);
        Assert.Null(result.Decision);
    }
}
