"""Locally insert the optional long-press achievement recalculation feature."""
import re
from pathlib import Path

ROOT = Path("src/SwashbucklerDiary.Rcl")
MARKUP = ROOT / "Pages/Mine/MinePage.razor"
PAGE = ROOT / "Pages/Mine/MinePage.razor.cs"
SERVICE = ROOT / "Services/Data/AchievementService/AchievementService.cs"
INTERFACE = ROOT / "Services/Data/AchievementService/IAchievementService.cs"


def configure_paths(paths):
    global MARKUP, PAGE, SERVICE, INTERFACE
    MARKUP = Path(paths["mine_page_markup"])
    PAGE = Path(paths["mine_page"])
    SERVICE = Path(paths["achievement_service"])
    INTERFACE = Path(paths["achievement_interface"])

SERVICE_CODE = '''        // Rebuild only diary and word achievements, including already completed ones.
        public async Task RecalculateDiaryAchievementsAsync(List<DiaryModel> diaries)
        {
            var definitions = Achievements
                .Where(a => a.Kind is Achievement.Diary or Achievement.Word)
                .ToList();

            // Records are keyed by name, so ambiguous names cannot be updated safely.
            if (definitions.Any(a => string.IsNullOrWhiteSpace(a.Name) || a.Steps <= 0) ||
                Achievements.Where(a => !string.IsNullOrWhiteSpace(a.Name))
                    .GroupBy(a => a.Name, StringComparer.Ordinal)
                    .Any(g => g.Count() > 1 && g.Any(a => a.Kind is Achievement.Diary or Achievement.Word)))
            {
                throw new InvalidOperationException("Diary and word achievements require unique names and positive steps.");
            }

            var timeline = diaries.Where(d => !d.Template)
                .OrderBy(d => d.CreateTime).ThenBy(d => d.Id)
                .Select(d => (d.CreateTime, Words: d.GetWordCount()))
                .ToList();

            var diaryDates = new List<DateTime>();
            var wordMilestones = new List<(int Total, DateTime Time)>();
            int totalWords = 0;
            foreach (var diary in timeline)
            {
                diaryDates.Add(diary.CreateTime);
                totalWords = checked(totalWords + diary.Words);
                wordMilestones.Add((totalWords, diary.CreateTime));
            }

            foreach (var definition in definitions)
            {
                int total = definition.Kind == Achievement.Diary ? diaryDates.Count : totalWords;
                bool completed = total >= definition.Steps;
                DateTime completedTime = default;
                if (completed)
                {
                    completedTime = definition.Kind == Achievement.Diary
                        ? diaryDates[definition.Steps - 1]
                        : wordMilestones.First(m => m.Total >= definition.Steps).Time;
                }

                var record = await _userAchievementRepository
                    .GetFirstAsync(a => a.AchievementName == definition.Name).ConfigureAwait(false);
                if (record is null)
                {
                    record = new UserAchievementModel { AchievementName = definition.Name };
                    record = await _userAchievementRepository.InsertReturnEntityAsync(record).ConfigureAwait(false);
                }

                record.CompleteRate = Math.Min(total, definition.Steps);
                record.IsCompleted = completed;
                record.CompletedTime = completedTime;
                await _userAchievementRepository.UpdateAsync(record,
                    a => new { a.CompleteRate, a.IsCompleted, a.CompletedTime }).ConfigureAwait(false);
            }

            var diaryState = await _userStateModelRepository
                .InsertOrUpdateAsync(Achievement.Diary, diaryDates.Count).ConfigureAwait(false);
            var wordState = await _userStateModelRepository
                .InsertOrUpdateAsync(Achievement.Word, totalWords).ConfigureAwait(false);
            UserStateChanged?.Invoke(diaryState);
            UserStateChanged?.Invoke(wordState);
        }

'''

PAGE_CODE = '''        private CancellationTokenSource? achievementPress;
        private long? achievementPointer;
        private bool suppressAchievementClick;
        private bool recalculatingAchievements;

        private static bool IsAchievementEntry(DynamicListItem item) => item.Text == "Achievement";

        private async Task BeginAchievementPress(DynamicListItem item, PointerEventArgs e)
        {
            if (!IsAchievementEntry(item) || e.Button != 0 || achievementPress is not null)
                return;

            suppressAchievementClick = false;
            if (recalculatingAchievements)
                return;

            var press = new CancellationTokenSource();
            achievementPress = press;
            achievementPointer = e.PointerId;
            try
            {
                await Task.Delay(650, press.Token);
                suppressAchievementClick = true;
                recalculatingAchievements = true;
                var diaries = await DiaryService.QueryDiariesAsync();
                await AchievementService.RecalculateDiaryAchievementsAsync(diaries);
                await AlertService.SuccessAsync("成就重新计算成功");
            }
            catch (OperationCanceledException) when (press.IsCancellationRequested)
            {
                // A short press or a scroll cancels the timer.
            }
            catch (Exception ex)
            {
                Logger.LogError(ex, "Recalculate diary achievements failed");
            }
            finally
            {
                if (ReferenceEquals(achievementPress, press))
                {
                    achievementPress = null;
                    achievementPointer = null;
                }
                press.Dispose();
                recalculatingAchievements = false;
            }
        }

        private void EndAchievementPress(PointerEventArgs e)
        {
            if (achievementPointer != e.PointerId)
                return;
            achievementPress?.Cancel();
            achievementPress = null;
            achievementPointer = null;
        }

        private async Task HandleEntryClick(DynamicListItem item)
        {
            if (IsAchievementEntry(item) && suppressAchievementClick)
            {
                suppressAchievementClick = false;
                return;
            }
            await item.OnClick.InvokeAsync();
        }

        protected override async ValueTask DisposeAsyncCore()
        {
            achievementPress?.Cancel();
            achievementPress = null;
            achievementPointer = null;
            await base.DisposeAsyncCore();
        }

'''


def insert_before(text, pattern, addition, name):
    matches = list(re.finditer(pattern, text, re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f"{name}结构无法唯一识别，已停止长按重算更新")
    pos = matches[0].start()
    return text[:pos] + addition + text[pos:]


def add_using(text, namespace, nl):
    if re.search(r"^\s*using\s+" + re.escape(namespace) + r"\s*;", text, re.M):
        return text
    # Keep directives at the top of the file, after any leading comments.
    matches = list(re.finditer(r"^using\s+[^\r\n]+;", text, re.M))
    if not matches:
        raise ValueError("未找到 using 声明")
    pos = matches[0].start()
    return text[:pos] + "using " + namespace + ";" + nl + text[pos:]


def patch_markup(text, nl):
    if "BeginAchievementPress(item, e)" in text:
        if text.count("BeginAchievementPress(item, e)") != 2 or text.count("HandleEntryClick(item)") != 2:
            raise ValueError("长按菜单修改不完整，请先检查 MinePage.razor")
        return text
    pattern = re.compile(
        r'<MListItem\b[^>]*\bOnClick="item\.OnClick"[^>]*>.*?</MListItem>', re.S)
    matches = list(pattern.finditer(text))
    if len(matches) != 2 or not re.search(r'@foreach\s*\(var item in (?:entryLists|ViewLists\b)', text):
        raise ValueError("个人主页菜单结构已变化，请检查桌面和移动菜单")
    wrapper = ('<div style="@(IsAchievementEntry(item) ? "touch-action:pan-y;user-select:none;-webkit-touch-callout:none;" : null)"' + nl +
               '    @onpointerdown="e => BeginAchievementPress(item, e)"' + nl +
               '    @onpointerup="EndAchievementPress"' + nl +
               '    @onpointercancel="EndAchievementPress"' + nl +
               '    @onpointerleave="EndAchievementPress"' + nl +
               '    @oncontextmenu:preventDefault="IsAchievementEntry(item)">')
    for m in reversed(matches):
        line_start = text.rfind("\n", 0, m.start()) + 1
        indent = text[line_start:m.start()]
        if indent.strip():
            raise ValueError("菜单标签位置无法安全识别")
        inner = m.group().replace('OnClick="item.OnClick"',
                                  'OnClick="() => HandleEntryClick(item)"', 1)
        wrapped = wrapper.replace(nl, nl + indent) + \
            nl + indent + inner + nl + indent + '</div>'
        text = text[:m.start()] + wrapped + text[m.end():]
    return text


def patch_page(text, nl):
    notification = 'await AlertService.SuccessAsync("成就重新计算成功");'
    # Normalize earlier generated calls, including the accidental double semicolon.
    for call in (
        'await AlertService.SuccessAsync("成就重新计算成功", 1200)',
        'await AlertService.SuccessAsync("成就重新计算成功", timeout: 1200)',
        'await AlertService.SuccessAsync(null, "成就重新计算成功", 1200)',
        'await AlertService.SuccessAsync("成就重新计算成功")',
    ):
        text = re.sub(re.escape(call) + r';+', lambda _: notification, text)
    if "BeginAchievementPress(" in text:
        if all(x in text for x in ("HandleEntryClick(", "EndAchievementPress(", "RecalculateDiaryAchievementsAsync(")):
            notification = 'await AlertService.SuccessAsync("成就重新计算成功");'

            if notification in text:
                return text

            pattern = r'(?m)^([ \t]*)await AchievementService\.RecalculateDiaryAchievementsAsync\(diaries\);[ \t]*'
            matches = list(re.finditer(pattern, text))

            if len(matches) != 1:
                raise ValueError("无法唯一定位成就重算调用")

            match = matches[0]
            return (
                text[:match.end()]
                + nl
                + match.group(1)
                + notification
                + text[match.end():]
            )

        raise ValueError("长按逻辑修改不完整，请先检查 MinePage.razor.cs")
    if not re.search(r'\bIDiaryService\s+DiaryService\b', text) or not re.search(r'\bLogger\s*\{', text):
        raise ValueError("个人主页缺少 DiaryService 或 Logger")
    if "DisposeAsyncCore(" in text:
        raise ValueError("个人主页已有释放逻辑，请先检查如何合并长按清理")
    types = [t for t in ("DynamicListItem", "EntryListItem")
             if re.search(r'\b(?:List<|List<\s*)' + t + r'\s*>', text)]
    if len(types) != 1:
        raise ValueError("无法识别个人主页菜单项类型")
    item_type = types[0]
    title = "Text" if item_type == "DynamicListItem" else "Title"
    code = PAGE_CODE.replace("DynamicListItem", item_type).replace(
        "item.Text", "item." + title)
    code = code.replace("\n", nl)
    text = add_using(text, "Microsoft.AspNetCore.Components.Web", nl)
    # 插在类体开头，避免依赖上游生命周期方法的名称或顺序。
    matches = list(re.finditer(
        r'\bpartial\s+class\s+MinePage\s*:\s*ImportantComponentBase\s*\{', text))
    if len(matches) != 1 or not re.search(r'\bTo\("achievement"\)', text):
        raise ValueError("个人主页类或成就入口结构已变化")
    pos = matches[0].end()
    return text[:pos] + nl + code.rstrip() + nl + text[pos:]


def patch_interface(text, nl):
    if "RecalculateDiaryAchievementsAsync(" in text:
        return text
    pattern = r'^        Task<List<AchievementModel>> GetAchievements\(\);[^\S\r\n]*\r?$'
    matches = list(re.finditer(pattern, text, re.M))
    if len(matches) != 1:
        raise ValueError("成就接口结构已变化")
    pos = matches[0].end()
    # Place insertion before the CR in CRLF.
    if pos and text[pos - 1] == "\r":
        pos -= 1
    return text[:pos] + nl + nl + '        Task RecalculateDiaryAchievementsAsync(List<DiaryModel> diaries);' + text[pos:]


def patch_service(text, nl):
    if "RecalculateDiaryAchievementsAsync(" in text:
        return text
    required = ("_userAchievementRepository", "_userStateModelRepository",
                "Achievements", "InsertReturnEntityAsync", "CheckAchievement(",
                "UserStateChanged")
    if not all(token in text for token in required):
        raise ValueError("成就服务结构已变化，请检查仓储和成就配置")
    text = add_using(text, "SwashbucklerDiary.Rcl.Extensions", nl)
    return insert_before(text, r'^        private async Task<List<string>> CheckAchievement\s*\(',
                         SERVICE_CODE.replace("\n", nl), "成就服务")


def prepare_achievement_recalculate(project, read_utf8, encode, pending):
    """Build all four edits before returning any, using already planned content."""
    def load(rel):
        path = project / rel
        if path in pending:
            data = pending[path]
            return data.decode("utf-8-sig"), data.startswith(b"\xef\xbb\xbf"), "\r\n" if b"\r\n" in data else "\n"
        return read_utf8(path)

    plan = []
    for rel, transform in ((MARKUP, patch_markup), (PAGE, patch_page),
                           (INTERFACE, patch_interface), (SERVICE, patch_service)):
        old, bom, nl = load(rel)
        new = transform(old, nl)
        if new != old:
            plan.append((project / rel, encode(new, bom)))
    return plan
