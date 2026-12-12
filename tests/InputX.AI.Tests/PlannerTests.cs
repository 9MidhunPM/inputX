using System.Net;
using System.Text;
using System.Text.Json;
using InputX.Core;

namespace InputX.AI.Tests;

public class PlannerTests
{
    private sealed class Time : IClock { public long Milliseconds { get; set; } }
    private sealed class Transport : HttpMessageHandler
    {
        public string? Body;
        public int Count;
        public HttpStatusCode Status=HttpStatusCode.OK;
        public string Reply = Envelope(Example("suggestion"));
        public Func<CancellationToken,Task>? Pause;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage message,CancellationToken token)
        {
            Assert.Equal(HttpMethod.Post,message.Method);
            Assert.Equal("https://api.openai.com/v1/responses",message.RequestUri!.AbsoluteUri);
            Assert.Equal("Bearer",message.Headers.Authorization?.Scheme);
            Body=await message.Content!.ReadAsStringAsync(token);
            Count++;
            if (Pause!=null) await Pause(token);
            return new(Status) { Content=new StringContent(Reply) };
        }
    }

    internal static string Example(string name) => File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "../../../../../examples/"+name+".json"));
    public static string Envelope(string value) => JsonSerializer.Serialize(new
    {
        status="completed", usage=new { total_tokens=12 },
        output=new object[] { new { type="reasoning" },new { type="message",role="assistant",status="completed",
            content=new[] { new { type="output_text",text=value } } } }
    });
    private readonly Time time = new();
    private readonly Transport handler = new();
    private readonly LunaPlanner planner;
    private static Profile Profile => Profiles.Read(Encoding.UTF8.GetBytes(Example("profile")));
    public PlannerTests() => planner=new(new(handler),time,()=>Guid.NewGuid().ToString("N"));
    private static Payload PayloadFor(Analysis task=Analysis.Suggest) =>
        new(task,task is Analysis.Suggest or Analysis.Arrange ? Profile.Actions : [],task==Analysis.Suggest ? "Help" : "", "",
            task==Analysis.Discover ? [137,80,78,71,13,10,26,10] : []);

    [Fact]
    public async Task StrictBodyHasNoLocalAuthorityOrIdentityAndApprovalIsSingleUse()
    {
        var payload=PayloadFor();
        Assert.Equal(Problem.Consent,(await planner.PlanAsync(payload,default)).Problem);
        Assert.Equal(0,handler.Count);
        payload.Approve();
        var result=await planner.PlanAsync(payload,default);
        Assert.Equal(Problem.None,result.Problem);
        Assert.Equal("a_b6w2",result.Advice!.ActionId);
        Assert.Equal(12,planner.Tokens);
        using var doc=JsonDocument.Parse(handler.Body!);
        var root=doc.RootElement;
        Assert.Equal("gpt-6-luna",root.GetProperty("model").GetString());
        Assert.False(root.GetProperty("store").GetBoolean());
        Assert.False(root.TryGetProperty("tools",out _));
        var format=root.GetProperty("text").GetProperty("format");
        Assert.True(format.GetProperty("strict").GetBoolean());
        Assert.Equal("json_schema",format.GetProperty("type").GetString());
        Assert.Equal(JsonValueKind.Object,format.GetProperty("schema").ValueKind);
        var input=root.GetProperty("input")[0].GetProperty("content")[0].GetProperty("text").GetString();
        Assert.Equal(payload.Text,input);
        foreach (var secret in new[]{"binding","aliases","profile_id","p_k92n","path","window","title","process_id","verified","\"P\""})
            Assert.DoesNotContain(secret,input!);
        Assert.Equal(Problem.Consent,(await planner.PlanAsync(payload,default)).Problem);
        Assert.Equal(1,handler.Count);
    }

    [Theory]
    [InlineData(401,Problem.Access)]
    [InlineData(403,Problem.Access)]
    [InlineData(400,Problem.Rejected)]
    [InlineData(404,Problem.Rejected)]
    [InlineData(422,Problem.Rejected)]
    [InlineData(429,Problem.Limit)]
    [InlineData(503,Problem.Offline)]
    [InlineData(307,Problem.Offline)]
    public async Task NoRetry(int status,Problem expected)
    {
        handler.Status=(HttpStatusCode)status;
        Assert.Equal(expected,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
        Assert.Equal(1,handler.Count);
    }

    [Theory]
    [InlineData("completed","incomplete")]
    [InlineData("output_text","refusal")]
    [InlineData("message","function_call")]
    [InlineData("assistant","user")]
    [InlineData("reasoning","computer_call")]
    [InlineData("\"status\":","\"status\":\"completed\",\"status\":")]
    public async Task RefusalsToolsIncompleteAndDuplicateKeysCannotBecomeAdvice(string from,string to)
    {
        handler.Reply=handler.Reply.Replace(from,to);
        Assert.Equal(Problem.Invalid,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
    }

    [Fact]
    public async Task CancellationAndConcurrentRequests()
    {
        var wait=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var inside=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        handler.Pause=_=>{inside.TrySetResult();return wait.Task;};
        using var cancel=new CancellationTokenSource();
        var first=planner.PlanAsync(PayloadFor().Approve(),cancel.Token);
        await inside.Task.WaitAsync(TimeSpan.FromSeconds(3));
        Assert.Equal(Problem.Busy,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
        cancel.Cancel();
        wait.SetResult();
        Assert.Equal(Problem.Cancelled,(await first).Problem);
        Assert.Equal(1,handler.Count);
    }

    [Fact]
    public async Task EnforceRollingMinuteAndSessionCeilings()
    {
        for (int minute=0;minute<4;minute++)
        {
            for (int i=0;i<10;i++)
                Assert.Equal(Problem.None,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
            Assert.Equal(Problem.Limit,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
            time.Milliseconds+=60001;
        }
        Assert.Equal(Problem.Limit,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
        Assert.Equal(40,handler.Count);
    }

    [Fact]
    public async Task NoCredentialOrExplanationCannotSuggest()
    {
        var offline=new LunaPlanner(new(handler),time,()=>null);
        Assert.Equal(Problem.Access,(await offline.PlanAsync(PayloadFor().Approve(),default)).Problem);
        Assert.Equal(0,handler.Count);
        Assert.Equal(Problem.Invalid,(await planner.PlanAsync(PayloadFor(Analysis.Explain).Approve(),default)).Problem);
    }

    [Theory]
    [InlineData(Analysis.Discover,"discovery")]
    [InlineData(Analysis.Arrange,"board")]
    public async Task DraftOnlyOperationsUseCorrectSchema(Analysis task,string expected)
    {
        handler.Reply=Envelope(Example(expected));
        var result=await planner.PlanAsync(PayloadFor(task).Approve(),default);
        Assert.Equal(Problem.None,result.Problem);
        Assert.Null(result.Advice);
        Assert.Contains("inputx_"+expected,handler.Body);
        if (task==Analysis.Discover) Assert.Contains("input_image",handler.Body);
        else Assert.DoesNotContain("input_image",handler.Body);
    }

    [Fact]
    public async Task NetworkAndDeadlinesAreTypedFailures()
    {
        handler.Pause=_=>throw new HttpRequestException();
        Assert.Equal(Problem.Offline,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
        handler.Pause=_=>throw new TaskCanceledException();
        Assert.Equal(Problem.Timeout,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
        handler.Pause=null;
        handler.Reply=new string(' ',300000);
        Assert.Equal(Problem.Invalid,(await planner.PlanAsync(PayloadFor().Approve(),default)).Problem);
    }
}
