using Microsoft.AspNetCore.Components;
using SqlSugar;
using SwashbucklerDiary.Shared;
using System.Linq.Expressions;

namespace SwashbucklerDiary.Rcl.Pages;

public partial class SearchPage
{
    [Flags]
    private enum MissingAttribute { None = 0, Tags = 1, Weather = 2, Mood = 4, Location = 8, Files = 16 }
    private enum MissingMode { Priority = 0, Either = 1 }

    private MissingAttribute missingAttributes, pendingMissingAttributes;
    private bool showMissingAttributes;
    private Dictionary<MissingAttribute, MissingMode> missingModes = new();
    private Dictionary<MissingAttribute, MissingMode> pendingMissingModes = new();
    private bool HasMissing(MissingAttribute attribute) => (missingAttributes & attribute) != 0;
    private bool PendingMissing(MissingAttribute attribute) => (pendingMissingAttributes & attribute) != 0;
    private MissingMode Mode(MissingAttribute attribute) => missingModes.GetValueOrDefault(attribute);
    private MissingMode PendingMode(MissingAttribute attribute) => pendingMissingModes.GetValueOrDefault(attribute);

    private void OpenMissingAttributes()
    {
        pendingMissingAttributes = missingAttributes;
        pendingMissingModes = new(missingModes);
        showMissingAttributes = true;
    }

    private void SetPendingMissing(MissingAttribute attribute, ChangeEventArgs e)
    {
        if (e.Value is true) pendingMissingAttributes |= attribute;
        else pendingMissingAttributes &= ~attribute;
    }

    private void SetPendingMode(MissingAttribute attribute, ChangeEventArgs e)
    {
        if (Enum.TryParse<MissingMode>(e.Value?.ToString(), out var mode) && Enum.IsDefined(mode))
            pendingMissingModes[attribute] = mode;
    }

    private async Task ApplyMissingAttributes()
    {
        missingAttributes = pendingMissingAttributes;
        missingModes = new(pendingMissingModes);
        showMissingAttributes = false;
        await UpdateDiariesAsync();
    }

    private static readonly Expression<Func<DiaryModel, bool>> NoTags =
        it => !SqlFunc.Subqueryable<DiaryTagModel>().Where(t => t.DiaryId == it.Id).Any();
    private static readonly Expression<Func<DiaryModel, bool>> NoWeather =
        it => it.Weather == null || it.Weather.Trim() == "";
    private static readonly Expression<Func<DiaryModel, bool>> NoMood =
        it => it.Mood == null || it.Mood.Trim() == "";
    private static readonly Expression<Func<DiaryModel, bool>> NoLocation =
        it => it.Location == null || it.Location.Trim() == "";
    private static readonly Expression<Func<DiaryModel, bool>> NoFiles =
        it => !SqlFunc.Subqueryable<DiaryResourceModel>().Where(r => r.DiaryId == it.Id).Any();

    private sealed class ReplaceParameter(ParameterExpression from, ParameterExpression to) : ExpressionVisitor
    {
        protected override Expression VisitParameter(ParameterExpression node) => node == from ? to : node;
    }

    private static Expression<Func<DiaryModel, bool>> Combine(
        Expression<Func<DiaryModel, bool>> left, Expression<Func<DiaryModel, bool>> right, bool and)
    {
        var parameter = left.Parameters[0];
        var body = new ReplaceParameter(right.Parameters[0], parameter).Visit(right.Body)!;
        return Expression.Lambda<Func<DiaryModel, bool>>(
            and ? Expression.AndAlso(left.Body, body) : Expression.OrElse(left.Body, body), parameter);
    }

    private Expression<Func<DiaryModel, bool>> WithMissing(
        Expression<Func<DiaryModel, bool>> normal, MissingAttribute attribute,
        Expression<Func<DiaryModel, bool>> missing)
    {
        if (!HasMissing(attribute)) return normal;
        if (Mode(attribute) == MissingMode.Priority) return missing;
        return Combine(normal, missing, false);
    }

    private Expression<Func<DiaryModel, bool>> WithMissingTags(
        Expression<Func<DiaryModel, bool>> normal, List<Guid> ids, bool all)
    {
        if (!HasMissing(MissingAttribute.Tags)) return normal;
        if (Mode(MissingAttribute.Tags) == MissingMode.Priority) return NoTags;
        // Use correlated subqueries instead of navigation Any in the OR expression.
        Expression<Func<DiaryModel, bool>> match;
        if (all)
        {
            match = it => true;
            foreach (var id in ids)
            {
                var tagId = id;
                Expression<Func<DiaryModel, bool>> one = it =>
                    SqlFunc.Subqueryable<DiaryTagModel>().Where(t => t.DiaryId == it.Id && t.TagId == tagId).Any();
                match = Combine(match, one, true);
            }
        }
        else
            match = it => SqlFunc.Subqueryable<DiaryTagModel>()
                .Where(t => t.DiaryId == it.Id && ids.Contains(t.TagId)).Any();
        return Combine(match, NoTags, false);
    }

    private Expression<Func<DiaryModel, bool>> WithMissingFiles(
        Expression<Func<DiaryModel, bool>> normal, List<MediaResource> types, bool all)
    {
        if (!HasMissing(MissingAttribute.Files)) return normal;
        if (Mode(MissingAttribute.Files) == MissingMode.Priority) return NoFiles;
        Expression<Func<DiaryModel, bool>> match;
        if (all)
        {
            match = it => true;
            foreach (var type in types)
            {
                var resourceType = type;
                Expression<Func<DiaryModel, bool>> one = it => SqlFunc.Subqueryable<DiaryResourceModel>()
                    .LeftJoin<ResourceModel>((dr, r) => dr.ResourceUri == r.ResourceUri)
                    .Where((dr, r) => dr.DiaryId == it.Id && r.ResourceType == resourceType).Any();
                match = Combine(match, one, true);
            }
        }
        else
            match = it => SqlFunc.Subqueryable<DiaryResourceModel>()
                .LeftJoin<ResourceModel>((dr, r) => dr.ResourceUri == r.ResourceUri)
                .Where((dr, r) => dr.DiaryId == it.Id && types.Contains(r.ResourceType)).Any();
        return Combine(match, NoFiles, false);
    }
}
