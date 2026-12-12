using InputX.Core;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using static InputX.AI.Tests.PlannerTests;

namespace InputX.AI.Tests;

public class ContractTests
{
    private static JsonElement Parse(string text) => JsonDocument.Parse(text,new JsonDocumentOptions { AllowDuplicateProperties=false }).RootElement;
    private static void Validate(JsonElement value,JsonElement spec)
    {
        if (spec.TryGetProperty("enum",out var options))
            Assert.Contains(options.EnumerateArray(),o => JsonElement.DeepEquals(o,value));
        if (spec.TryGetProperty("const",out var constant)) Assert.True(JsonElement.DeepEquals(value,constant));
        switch (spec.GetProperty("type").GetString())
        {
            case "object":
                Assert.False(spec.GetProperty("additionalProperties").GetBoolean());
                var properties = spec.GetProperty("properties").EnumerateObject().Select(p=>p.Name).Order().ToArray();
                Assert.Equal(properties,value.EnumerateObject().Select(p=>p.Name).Order());
                Assert.Equal(properties,spec.GetProperty("required").EnumerateArray().Select(i=>i.GetString()!).Order());
                foreach (var p in value.EnumerateObject()) Validate(p.Value,spec.GetProperty("properties").GetProperty(p.Name));
                break;
            case "integer":
                Assert.InRange(value.GetInt32(),spec.TryGetProperty("minimum",out var min)?min.GetInt32():int.MinValue,
                    spec.TryGetProperty("maximum",out var max)?max.GetInt32():int.MaxValue);
                break;
            case "string":
                var s=value.GetString()!;
                Assert.InRange(s.Length,spec.TryGetProperty("minLength",out var shortLimit)?shortLimit.GetInt32():0,
                    spec.TryGetProperty("maxLength",out var longLimit)?longLimit.GetInt32():int.MaxValue);
                if (spec.TryGetProperty("pattern",out var regex)) Assert.Matches(regex.GetString()!,s);
                break;
            case "boolean": _=value.GetBoolean(); break;
            case "array":
                Assert.InRange(value.GetArrayLength(),spec.TryGetProperty("minItems",out var few)?few.GetInt32():0,
                    spec.TryGetProperty("maxItems",out var many)?many.GetInt32():int.MaxValue);
                foreach (var item in value.EnumerateArray()) Validate(item,spec.GetProperty("items"));
                break;
            default: Assert.Fail("Unexpected schema type"); break;
        }
    }

    [Fact]
    public void FourExamplesAndAllAdversarialCases()
    {
        foreach (var n in new[]{"profile","board","discovery","suggestion"})
            Validate(Parse(Example(n)),Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"../../../../../contracts/"+n+".schema.json"))));
        var p=Profiles.Read(Encoding.UTF8.GetBytes(Example("profile")));
        var discovery=Drafts.Discover(Example("discovery"));
        Assert.Equal(p.Actions.Length,discovery.Rows.Count(r=>r.Status=="visible"));
        Assert.All(p.Actions,a=>Assert.Contains(discovery.Rows,r=>r.Status=="visible" && r.Label==a.Label && r.BindingText==a.Binding.Code));
        var ids=p.Actions.Select(a=>a.Id).ToArray();
        Assert.Equal(ids.Length,Drafts.Arrange(Example("board"),ids).Tiles.Length);
        foreach (var c in Parse(Example("cases")).EnumerateArray())
        {
            string actual;
            try { actual=Drafts.Suggest(c.GetProperty("proposal").GetRawText(),ids,false).Kind=="suggest"?"preview":"display"; }
            catch (InvalidDataException) { actual="reject"; }
            Assert.Equal(c.GetProperty("expected").GetString(),actual);
        }
    }

    [Theory]
    [InlineData("a_b6w2","a_m2n8")]
    [InlineData("a_b6w2","a_tttt")]
    [InlineData("interact","right")]
    [InlineData("interact","shell")]
    [InlineData("\"slot\":","\"code\":\"A\",\"slot\":")]
    public void RejectWholeBadBoard(string from,string to)
        => Assert.Throws<InvalidDataException>(()=>Drafts.Arrange(Example("board").Replace(from,to),["a_b6w2","a_m2n8"]));

    [Fact]
    public void HostileOrIncompleteRowsNeverResolveAControl()
    {
        Assert.Throws<InvalidDataException>(()=>Drafts.Discover("{}"));
        Assert.Throws<InvalidDataException>(()=>Drafts.Discover(Example("discovery").Replace("Other","\\u202e")));
        Assert.Throws<InvalidDataException>(()=>Drafts.Discover(Example("discovery").Replace("visible","script")));
        Assert.Null(new RowDraft("Go","Ctrl+K","x","visible").Candidate);
        Assert.Null(new RowDraft("Go","K","x","ambiguous").Candidate);
        Assert.Null(new RowDraft("Go","K","","visible").Candidate);
    }
}
