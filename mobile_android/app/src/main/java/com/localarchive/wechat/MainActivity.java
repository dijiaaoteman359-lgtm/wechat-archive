package com.localarchive.wechat;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

/**
 * 微信档案 · Android 手机版。
 *
 * 本地阅读器定位：不直接读取手机微信数据库，只导入桌面端导出的单会话 JSON。
 * 所有档案保存在应用私有目录，不联网、不上传。
 */
public class MainActivity extends Activity {
    private static final int REQUEST_IMPORT = 17;

    private ArchiveRepository repository;
    private final List<Archive> archives = new ArrayList<>();
    private final List<LinearLayout> tabs = new ArrayList<>();

    private FrameLayout content;
    private LinearLayout bottomNav;
    private String currentTab = "home";
    private Archive openArchive;
    private String searchKeyword = "";
    private String searchArchiveId = null;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        configureWindow();
        repository = new ArchiveRepository(this);
        reloadArchives();

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BONE);

        content = new FrameLayout(this);
        root.addView(content, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        bottomNav = buildBottomNav();
        root.addView(bottomNav, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 66)));

        setContentView(root);
        render();
    }

    private void configureWindow() {
        Window window = getWindow();
        window.setStatusBarColor(Ui.INK);
        window.setNavigationBarColor(Ui.BONE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            int flags = View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            window.getDecorView().setSystemUiVisibility(flags);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.setNavigationBarDividerColor(Ui.LINE);
        }
    }

    private LinearLayout buildBottomNav() {
        LinearLayout wrapper = new LinearLayout(this);
        wrapper.setOrientation(LinearLayout.VERTICAL);
        wrapper.setBackgroundColor(Ui.PAPER);

        View line = new View(this);
        line.setBackgroundColor(Ui.LINE);
        wrapper.addView(line, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 1)));

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(Ui.dp(this, 6), 0, Ui.dp(this, 6), 0);
        wrapper.addView(row, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        addTab(row, "01", "首页", "home");
        addTab(row, "02", "档案", "archives");
        addTab(row, "03", "检索", "search");
        addTab(row, "04", "设置", "settings");
        return wrapper;
    }

    private void addTab(LinearLayout row, String index, String label, final String key) {
        LinearLayout item = new LinearLayout(this);
        item.setOrientation(LinearLayout.VERTICAL);
        item.setGravity(Gravity.CENTER);
        item.setPadding(0, Ui.dp(this, 7), 0, Ui.dp(this, 5));
        item.setBackgroundColor(Color.TRANSPARENT);
        item.setClickable(true);
        item.setFocusable(true);
        item.setDefaultFocusHighlightEnabled(false);
        item.setOnClickListener(v -> switchTab(key));

        TextView number = Ui.text(this, index, 8f, Ui.MUTED);
        number.setGravity(Gravity.CENTER);
        number.setLetterSpacing(0.12f);
        item.addView(number);

        TextView name = Ui.text(this, label, 12f, Ui.MUTED);
        name.setGravity(Gravity.CENTER);
        name.setPadding(0, Ui.dp(this, 1), 0, Ui.dp(this, 4));
        item.addView(name);

        View indicator = new View(this);
        indicator.setBackgroundColor(Ui.BRASS);
        LinearLayout.LayoutParams ip = new LinearLayout.LayoutParams(
                Ui.dp(this, 18), Ui.dp(this, 2));
        item.addView(indicator, ip);

        item.setTag(new Object[]{key, number, name, indicator});
        row.addView(item, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.MATCH_PARENT, 1f));
        tabs.add(item);
    }

    private void updateTabs() {
        for (LinearLayout item : tabs) {
            Object[] parts = (Object[]) item.getTag();
            String key = (String) parts[0];
            TextView number = (TextView) parts[1];
            TextView name = (TextView) parts[2];
            View indicator = (View) parts[3];
            boolean active = key.equals(currentTab) && openArchive == null;
            int color = active ? Ui.BRASS : Ui.MUTED;
            number.setTextColor(color);
            name.setTextColor(color);
            name.setTypeface(active ? Ui.BODY_BOLD : Ui.BODY);
            indicator.setVisibility(active ? View.VISIBLE : View.INVISIBLE);
        }
    }

    private void switchTab(String key) {
        hideKeyboard(getCurrentFocus());
        openArchive = null;
        currentTab = key;
        render();
    }

    private void hideKeyboard(View view) {
        if (view == null) {
            return;
        }
        InputMethodManager manager = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (manager != null) {
            manager.hideSoftInputFromWindow(view.getWindowToken(), 0);
        }
    }

    private void render() {
        if (bottomNav != null) {
            bottomNav.setVisibility(openArchive == null ? View.VISIBLE : View.GONE);
        }
        updateTabs();
        content.removeAllViews();
        if (openArchive != null) {
            content.addView(buildChatScreen(openArchive), fullParams());
        } else if ("archives".equals(currentTab)) {
            content.addView(buildArchiveScreen(), fullParams());
        } else if ("search".equals(currentTab)) {
            content.addView(buildSearchScreen(), fullParams());
        } else if ("settings".equals(currentTab)) {
            content.addView(buildSettingsScreen(), fullParams());
        } else {
            content.addView(buildHomeScreen(), fullParams());
        }
    }

    private FrameLayout.LayoutParams fullParams() {
        return new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
    }

    private void reloadArchives() {
        archives.clear();
        archives.addAll(repository.loadAll());
    }

    // ---------------------------------------------------------------- 首页

    private View buildHomeScreen() {
        LinearLayout page = scrollPage();
        page.addView(pageHeader("PRIVATE ARCHIVE / 001", "微信档案",
                "把聊天记录留在自己的设备里。"));

        LinearLayout stats = Ui.card(this);
        stats.setPadding(Ui.dp(this, 18), Ui.dp(this, 16), Ui.dp(this, 18), Ui.dp(this, 16));
        LinearLayout statsRow = new LinearLayout(this);
        statsRow.setOrientation(LinearLayout.HORIZONTAL);
        statsRow.setGravity(Gravity.CENTER_VERTICAL);

        statsRow.addView(statBlock(String.format("%02d", archives.size()), "档案"), weight());
        statsRow.addView(verticalDivider(), new LinearLayout.LayoutParams(
                Ui.dp(this, 1), Ui.dp(this, 40)));
        statsRow.addView(statBlock(String.format("%03d", totalMessages()), "消息"), weight());
        statsRow.addView(verticalDivider(), new LinearLayout.LayoutParams(
                Ui.dp(this, 1), Ui.dp(this, 40)));
        statsRow.addView(statBlock(archives.isEmpty() ? "—" : shortDate(archives.get(0).exportedAt), "最近导入"), weight());
        stats.addView(statsRow);
        page.addView(stats, Ui.withTop(18, this));

        TextView section = Ui.display(this, "最近档案", 18f, Ui.INK);
        LinearLayout sectionHead = new LinearLayout(this);
        sectionHead.setOrientation(LinearLayout.HORIZONTAL);
        sectionHead.setGravity(Gravity.CENTER_VERTICAL);
        sectionHead.addView(section);
        sectionHead.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));
        TextView all = Ui.link(this, "全部  →");
        all.setOnClickListener(v -> switchTab("archives"));
        sectionHead.addView(all);
        page.addView(sectionHead, Ui.withTop(22, this));

        if (archives.isEmpty()) {
            page.addView(emptyCard("还没有档案", "导入桌面端导出的 JSON，即可在手机上离线阅读与检索。"), Ui.withTop(12, this));
        } else {
            int count = Math.min(2, archives.size());
            for (int i = 0; i < count; i++) {
                page.addView(archiveRow(archives.get(i), true), Ui.withTop(10, this));
            }
        }

        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.setPadding(0, Ui.dp(this, 4), 0, 0);
        TextView importButton = Ui.primaryButton(this, "导入 JSON 档案");
        importButton.setOnClickListener(v -> requestImport());
        TextView searchButton = Ui.outlineButton(this, "检索消息");
        searchButton.setOnClickListener(v -> switchTab("search"));
        LinearLayout.LayoutParams left = new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        left.rightMargin = Ui.dp(this, 10);
        actions.addView(importButton, left);
        actions.addView(searchButton, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        page.addView(actions, Ui.withTop(22, this));

        LinearLayout note = Ui.card(this);
        TextView noteTitle = Ui.eyebrow(this, "MOBILE EDITION");
        note.addView(noteTitle);
        TextView noteBody = Ui.text(this, "手机版不读取微信 App 数据库，只接收桌面端导出的单会话 JSON。所有档案保存在应用私有目录，不上传、不联网。", 12f, Ui.MUTED);
        noteBody.setLineSpacing(Ui.dp(this, 4), 1.0f);
        note.addView(noteBody, Ui.withTop(6, this));
        page.addView(note, Ui.withTop(20, this));

        TextView footer = Ui.text(this, "LOCAL ONLY  /  NO CLOUD", 9f, Ui.BRASS);
        footer.setLetterSpacing(0.12f);
        footer.setGravity(Gravity.CENTER);
        page.addView(footer, Ui.withTop(26, this));
        return wrap(page);
    }

    private LinearLayout statBlock(String value, String label) {
        LinearLayout block = new LinearLayout(this);
        block.setOrientation(LinearLayout.VERTICAL);
        block.setGravity(Gravity.CENTER);
        block.setPadding(Ui.dp(this, 4), 0, Ui.dp(this, 4), 0);
        TextView number = Ui.display(this, value, value.length() > 5 ? 13f : 24f, Ui.INK);
        number.setGravity(Gravity.CENTER);
        TextView text = Ui.eyebrow(this, label);
        text.setGravity(Gravity.CENTER);
        text.setLetterSpacing(0.08f);
        block.addView(number);
        block.addView(text, Ui.withTop(4, this));
        return block;
    }

    private View verticalDivider() {
        View view = new View(this);
        view.setBackgroundColor(Ui.LINE);
        return view;
    }

    private LinearLayout.LayoutParams weight() {
        return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
    }

    private LinearLayout emptyCard(String title, String body) {
        LinearLayout card = Ui.card(this);
        TextView heading = Ui.display(this, title, 17f, Ui.INK);
        TextView text = Ui.text(this, body, 12.5f, Ui.MUTED);
        text.setLineSpacing(Ui.dp(this, 4), 1.0f);
        card.addView(heading);
        card.addView(text, Ui.withTop(7, this));
        return card;
    }

    // ---------------------------------------------------------------- 档案库

    private View buildArchiveScreen() {
        LinearLayout page = scrollPage();
        page.addView(pageHeader("ARCHIVE LIBRARY / 002", "档案库",
                "导入桌面端 JSON 后，可离线浏览、检索与留存。"));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        TextView count = Ui.text(this, String.format("%02d 份档案", archives.size())
                + (hasDemoArchives() ? "   ·   含演示" : ""), 12f, Ui.MUTED);
        TextView importButton = Ui.outlineButton(this, "导入");
        importButton.setOnClickListener(v -> requestImport());
        bar.addView(count, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        bar.addView(importButton);
        page.addView(bar, Ui.withTop(18, this));

        if (archives.isEmpty()) {
            page.addView(emptyCard("档案库为空", "在首页点击“导入 JSON 档案”，选择桌面端导出的单会话 JSON 文件。"), Ui.withTop(14, this));
        } else {
            for (Archive archive : archives) {
                page.addView(archiveRow(archive, true), Ui.withTop(10, this));
            }
        }

        LinearLayout hint = Ui.card(this);
        TextView title = Ui.eyebrow(this, "HOW TO IMPORT");
        hint.addView(title);
        TextView body = Ui.text(this, "桌面端 →「聊天导出」→ 勾选 JSON 导出。\n手机端 → 选择导出的「会话名.json」文件，可一次多选。\n首次安装包含两份演示档案，长按任一档案可移除。", 12f, Ui.MUTED);
        body.setLineSpacing(Ui.dp(this, 4), 1.0f);
        hint.addView(body, Ui.withTop(7, this));
        page.addView(hint, Ui.withTop(22, this));
        return wrap(page);
    }

    private View archiveRow(Archive archive, boolean card) {
        LinearLayout row;
        if (card) {
            row = Ui.card(this);
        } else {
            row = new LinearLayout(this);
            row.setOrientation(LinearLayout.VERTICAL);
            row.setPadding(Ui.dp(this, 2), Ui.dp(this, 4), Ui.dp(this, 2), Ui.dp(this, 12));
        }
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setClickable(true);
        row.setFocusable(true);
        row.setOnClickListener(v -> {
            openArchive = archive;
            render();
        });
        row.setOnLongClickListener(v -> {
            confirmDelete(archive);
            return true;
        });

        LinearLayout left = new LinearLayout(this);
        left.setOrientation(LinearLayout.VERTICAL);
        TextView name = Ui.display(this, archive.name, 18f, Ui.INK);
        name.setMaxLines(2);
        name.setEllipsize(TextUtils.TruncateAt.END);
        left.addView(name);
        TextView meta = Ui.text(this, archive.spanLabel(), 10f, Ui.MUTED);
        meta.setMaxLines(1);
        meta.setEllipsize(TextUtils.TruncateAt.END);
        left.addView(meta, Ui.withTop(5, this));
        row.addView(left, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        LinearLayout right = new LinearLayout(this);
        right.setOrientation(LinearLayout.VERTICAL);
        right.setGravity(Gravity.END);
        TextView count = Ui.display(this, String.format("%02d", archive.messageCount()), 18f, Ui.BRASS);
        count.setGravity(Gravity.END);
        TextView unit = Ui.text(this, "条消息", 9f, Ui.MUTED);
        unit.setGravity(Gravity.END);
        right.addView(count);
        right.addView(unit);
        row.addView(right);

        TextView arrow = Ui.text(this, "›", 18f, Ui.BRASS);
        arrow.setPadding(Ui.dp(this, 10), 0, 0, 0);
        row.addView(arrow);
        return row;
    }

    private void confirmDelete(Archive archive) {
        new AlertDialog.Builder(this)
                .setTitle("移除此档案？")
                .setMessage("只会删除应用内的「" + archive.name + "」副本，不会影响原始文件或微信数据。")
                .setNegativeButton("取消", null)
                .setPositiveButton("移除", (dialog, which) -> {
                    repository.delete(archive);
                    reloadArchives();
                    render();
                    Toast.makeText(this, "已移除档案", Toast.LENGTH_SHORT).show();
                })
                .show();
    }

    // ---------------------------------------------------------------- 聊天记录

    private View buildChatScreen(Archive archive) {
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        screen.setBackgroundColor(Ui.BONE);
        screen.setPadding(Ui.dp(this, 24), Ui.dp(this, 14), Ui.dp(this, 24), 0);

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);
        TextView back = Ui.link(this, "‹  返回档案库");
        back.setOnClickListener(v -> {
            openArchive = null;
            render();
        });
        top.addView(back, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        top.addView(seal("W"));
        screen.addView(top);

        screen.addView(headerText("TRANSCRIPT / 003", archive.name,
                archive.exportedAt + "   ·   " + archive.messageCount() + " 条消息   ·   " + archive.spanLabel()), Ui.withTop(10, this));
        View rule = new View(this);
        rule.setBackgroundColor(Ui.LINE);
        screen.addView(rule, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 1)));

        if (archive.messages.isEmpty()) {
            screen.addView(emptyCard("此档案没有消息", "桌面端导出时可能选择了空会话或时间范围过窄。"), Ui.withTop(18, this));
            screen.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));
        } else {
            ListView list = new ListView(this);
            list.setBackgroundColor(Ui.BONE);
            list.setDivider(null);
            list.setDividerHeight(0);
            list.setPadding(0, 0, 0, Ui.dp(this, 22));
            list.setClipToPadding(false);
            list.setAdapter(new MessageAdapter(archive));
            screen.addView(list, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        }
        return screen;
    }

    private final class MessageAdapter extends BaseAdapter {
        private final Archive archive;

        MessageAdapter(Archive archive) {
            this.archive = archive;
        }

        @Override
        public int getCount() {
            return archive.messages.size();
        }

        @Override
        public Object getItem(int position) {
            return archive.messages.get(position);
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            Message message = archive.messages.get(position);
            LinearLayout item = new LinearLayout(MainActivity.this);
            item.setOrientation(LinearLayout.VERTICAL);
            item.setPadding(0, Ui.dp(MainActivity.this, 14),
                    0, Ui.dp(MainActivity.this, 14));

            if (position == 0 || !message.day().equals(archive.messages.get(position - 1).day())) {
                TextView day = Ui.eyebrow(MainActivity.this, message.day());
                day.setGravity(Gravity.CENTER);
                day.setPadding(0, Ui.dp(MainActivity.this, 2),
                        0, Ui.dp(MainActivity.this, 8));
                item.addView(day);
            }

            LinearLayout meta = new LinearLayout(MainActivity.this);
            meta.setOrientation(LinearLayout.HORIZONTAL);
            meta.setGravity(Gravity.CENTER_VERTICAL);
            TextView sender = Ui.text(MainActivity.this,
                    message.sender.isEmpty() ? "未知发送者" : message.sender, 11f, Ui.BRASS);
            sender.setTypeface(Ui.BODY_BOLD);
            meta.addView(sender, new LinearLayout.LayoutParams(
                    0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            TextView time = Ui.text(MainActivity.this,
                    message.time, 9f, Ui.MUTED);
            meta.addView(time);
            item.addView(meta);

            TextView body = Ui.text(MainActivity.this,
                    message.content.isEmpty() ? "[" + message.type + "]" : message.content,
                    14f, Ui.INK);
            body.setLineSpacing(Ui.dp(MainActivity.this, 5), 1.0f);
            body.setTextIsSelectable(true);
            item.addView(body, Ui.withTop(6, MainActivity.this));

            View line = new View(MainActivity.this);
            line.setBackgroundColor(Ui.LINE);
            item.addView(line, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(MainActivity.this, 1)));
            item.setPadding(0, Ui.dp(MainActivity.this, 14),
                    0, 0);
            return item;
        }
    }

    // ---------------------------------------------------------------- 检索

    private View buildSearchScreen() {
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        screen.setBackgroundColor(Ui.BONE);
        screen.setPadding(Ui.dp(this, 24), Ui.dp(this, 18), Ui.dp(this, 24), 0);

        screen.addView(pageHeader("ARCHIVE / RETRIEVE", "检索",
                "在已导入的档案里，快速找回一句话。"));

        LinearLayout searchCard = Ui.card(this);
        searchCard.setPadding(Ui.dp(this, 14), Ui.dp(this, 14),
                Ui.dp(this, 14), Ui.dp(this, 14));
        LinearLayout inputRow = new LinearLayout(this);
        inputRow.setOrientation(LinearLayout.HORIZONTAL);
        inputRow.setGravity(Gravity.CENTER_VERTICAL);

        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setText(searchKeyword);
        input.setHint("关键词，例如：会议、地址、文件名");
        input.setHintTextColor(Ui.MUTED);
        input.setTextColor(Ui.INK);
        input.setTextSize(14);
        input.setTypeface(Ui.BODY);
        input.setBackground(Ui.background(Color.rgb(255, 252, 245), Ui.LINE, 2, this));
        input.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 12), 0);
        input.setInputType(InputType.TYPE_CLASS_TEXT);
        input.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        input.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEARCH
                    || (event != null && event.getKeyCode() == KeyEvent.KEYCODE_ENTER)) {
                searchKeyword = input.getText().toString().trim();
                hideKeyboard(input);
                render();
                return true;
            }
            return false;
        });
        input.setTag("searchInput");
        inputRow.addView(input, new LinearLayout.LayoutParams(0, Ui.dp(this, 46), 1f));

        TextView go = Ui.primaryButton(this, "检索");
        go.setPadding(Ui.dp(this, 16), 0, Ui.dp(this, 16), 0);
        go.setOnClickListener(v -> {
            searchKeyword = input.getText().toString().trim();
            hideKeyboard(input);
            render();
        });
        LinearLayout.LayoutParams goParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(this, 46));
        goParams.leftMargin = Ui.dp(this, 8);
        inputRow.addView(go, goParams);
        searchCard.addView(inputRow);

        HorizontalScrollView chipsScroll = new HorizontalScrollView(this);
        chipsScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout chips = new LinearLayout(this);
        chips.setOrientation(LinearLayout.HORIZONTAL);
        chips.setPadding(0, Ui.dp(this, 12), 0, 0);
        addChip(chips, "全部档案", null);
        for (Archive archive : archives) {
            addChip(chips, archive.name, archive.id);
        }
        chipsScroll.addView(chips);
        searchCard.addView(chipsScroll);
        screen.addView(searchCard, Ui.withTop(14, this));

        List<SearchHit> hits = repository.search(archives, selectedArchive(), searchKeyword);
        LinearLayout resultHead = new LinearLayout(this);
        resultHead.setOrientation(LinearLayout.HORIZONTAL);
        resultHead.setGravity(Gravity.CENTER_VERTICAL);
        TextView resultTitle = Ui.display(this, searchKeyword.isEmpty() ? "等待输入" : "检索结果", 18f, Ui.INK);
        resultHead.addView(resultTitle);
        resultHead.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));
        TextView resultCount = Ui.text(this,
                searchKeyword.isEmpty() ? "READ ONLY" : String.format("%02d 条命中", hits.size()),
                9f, Ui.BRASS);
        resultCount.setLetterSpacing(0.08f);
        resultHead.addView(resultCount);
        screen.addView(resultHead, Ui.withTop(22, this));

        if (searchKeyword.isEmpty()) {
            screen.addView(emptyCard("输入关键词开始检索", "手机端在已导入档案中查找；需要按日期范围精确筛选时，请回到桌面端。"), Ui.withTop(12, this));
            screen.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));
        } else if (hits.isEmpty()) {
            screen.addView(emptyCard("没有找到匹配内容", "试试更短的关键词，或切换到“全部档案”。"), Ui.withTop(12, this));
            screen.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));
        } else {
            ListView list = new ListView(this);
            list.setBackgroundColor(Ui.BONE);
            list.setDivider(null);
            list.setDividerHeight(0);
            list.setPadding(0, Ui.dp(this, 10), 0, Ui.dp(this, 24));
            list.setClipToPadding(false);
            list.setAdapter(new SearchAdapter(hits, searchKeyword));
            screen.addView(list, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        }
        return screen;
    }

    private void addChip(LinearLayout container, String label, String archiveId) {
        boolean selected = (archiveId == null && searchArchiveId == null)
                || (archiveId != null && archiveId.equals(searchArchiveId));
        TextView chip = Ui.text(this, label, 11f, selected ? Color.rgb(250, 244, 231) : Ui.INK);
        chip.setPadding(Ui.dp(this, 12), Ui.dp(this, 7),
                Ui.dp(this, 12), Ui.dp(this, 7));
        chip.setBackground(Ui.background(selected ? Ui.INK : Color.TRANSPARENT,
                selected ? Ui.INK : Ui.LINE, 2, this));
        chip.setClickable(true);
        chip.setOnClickListener(v -> {
            searchArchiveId = archiveId;
            hideKeyboard(v);
            render();
        });
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.rightMargin = Ui.dp(this, 8);
        container.addView(chip, params);
    }

    private Archive selectedArchive() {
        if (searchArchiveId == null) {
            return null;
        }
        for (Archive archive : archives) {
            if (archive.id.equals(searchArchiveId)) {
                return archive;
            }
        }
        return null;
    }

    private final class SearchAdapter extends BaseAdapter {
        private final List<SearchHit> hits;
        private final String keyword;

        SearchAdapter(List<SearchHit> hits, String keyword) {
            this.hits = hits;
            this.keyword = keyword;
        }

        @Override
        public int getCount() {
            return hits.size();
        }

        @Override
        public Object getItem(int position) {
            return hits.get(position);
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            SearchHit hit = hits.get(position);
            LinearLayout card = Ui.card(MainActivity.this);
            card.setPadding(Ui.dp(MainActivity.this, 16), Ui.dp(MainActivity.this, 14),
                    Ui.dp(MainActivity.this, 16), Ui.dp(MainActivity.this, 14));
            card.setClickable(true);
            card.setOnClickListener(v -> {
                openArchive = hit.archive;
                render();
            });

            LinearLayout meta = new LinearLayout(MainActivity.this);
            meta.setOrientation(LinearLayout.HORIZONTAL);
            meta.setGravity(Gravity.CENTER_VERTICAL);
            TextView archive = Ui.eyebrow(MainActivity.this, hit.archive.name);
            meta.addView(archive, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
            TextView time = Ui.text(MainActivity.this, hit.message.time, 9f, Ui.MUTED);
            meta.addView(time);
            card.addView(meta);

            TextView content = Ui.text(MainActivity.this, "", 13f, Ui.INK);
            content.setText(Ui.highlighted(hit.message.content, keyword));
            content.setLineSpacing(Ui.dp(MainActivity.this, 4), 1.0f);
            card.addView(content, Ui.withTop(7, MainActivity.this));

            TextView sender = Ui.text(MainActivity.this, hit.message.sender, 10f, Ui.MUTED);
            card.addView(sender, Ui.withTop(7, MainActivity.this));

            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.bottomMargin = Ui.dp(MainActivity.this, 10);
            card.setLayoutParams(params);
            return card;
        }
    }

    // ---------------------------------------------------------------- 设置

    private View buildSettingsScreen() {
        LinearLayout page = scrollPage();
        page.addView(pageHeader("ARCHIVE / CONFIG", "设置",
                "手机版保持简单：本地、只读、可控。"));

        LinearLayout storage = Ui.card(this);
        TextView storageTitle = Ui.display(this, "本地存储", 18f, Ui.INK);
        storage.addView(storageTitle);
        TextView storageMeta = Ui.text(this,
                String.format("%02d 份档案  ·  %03d 条消息", archives.size(), totalMessages()),
                12f, Ui.MUTED);
        storage.addView(storageMeta, Ui.withTop(7, this));

        TextView clear = Ui.outlineButton(this, "清空所有档案");
        clear.setTextColor(Ui.DANGER);
        clear.setOnClickListener(v -> confirmClear());
        LinearLayout.LayoutParams clearParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clearParams.topMargin = Ui.dp(this, 14);
        storage.addView(clear, clearParams);
        page.addView(storage, Ui.withTop(18, this));

        LinearLayout importCard = Ui.card(this);
        TextView importTitle = Ui.eyebrow(this, "IMPORT");
        importCard.addView(importTitle);
        TextView importBody = Ui.text(this,
                "桌面端 →「聊天导出」→ 勾选 JSON。\n手机端 → 首页「导入 JSON 档案」→ 选择会话文件。\n\n导入后可离线浏览与检索；手机版不读取微信数据库，也不会上传内容。",
                12f, Ui.MUTED);
        importBody.setLineSpacing(Ui.dp(this, 4), 1.0f);
        importCard.addView(importBody, Ui.withTop(8, this));
        TextView importButton = Ui.outlineButton(this, "导入档案");
        importButton.setOnClickListener(v -> requestImport());
        importCard.addView(importButton, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT) {{
            topMargin = Ui.dp(MainActivity.this, 14);
        }});
        page.addView(importCard, Ui.withTop(14, this));

        LinearLayout about = Ui.card(this);
        TextView aboutTitle = Ui.eyebrow(this, "ABOUT");
        about.addView(aboutTitle);
        TextView name = Ui.display(this, "微信档案 · 手机版", 18f, Ui.INK);
        about.addView(name, Ui.withTop(7, this));
        TextView version = Ui.text(this, "v1.0.1   ·   与桌面端 v1.3.1 同一套视觉语言", 11f, Ui.MUTED);
        about.addView(version, Ui.withTop(5, this));
        TextView line = Ui.text(this,
                "本项目为本地个人工具，不提供账号登录、发送消息或云端同步能力。",
                11f, Ui.MUTED);
        line.setLineSpacing(Ui.dp(this, 4), 1.0f);
        about.addView(line, Ui.withTop(10, this));
        page.addView(about, Ui.withTop(14, this));

        TextView footer = Ui.text(this, "PRIVATE BY DEFAULT", 9f, Ui.BRASS);
        footer.setLetterSpacing(0.15f);
        footer.setGravity(Gravity.CENTER);
        page.addView(footer, Ui.withTop(28, this));
        return wrap(page);
    }

    private void confirmClear() {
        new AlertDialog.Builder(this)
                .setTitle("清空所有档案？")
                .setMessage("只会删除应用内导入的副本；原始 JSON、微信数据与电脑端导出结果不受影响。")
                .setNegativeButton("取消", null)
                .setPositiveButton("清空", (dialog, which) -> {
                    repository.clearAll();
                    reloadArchives();
                    openArchive = null;
                    render();
                    Toast.makeText(this, "已清空应用内档案", Toast.LENGTH_SHORT).show();
                })
                .show();
    }

    // ---------------------------------------------------------------- 导入

    private void requestImport() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{
                "application/json", "text/plain", "application/octet-stream"
        });
        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            startActivityForResult(Intent.createChooser(intent, "选择桌面端 JSON 档案"), REQUEST_IMPORT);
        } catch (Exception e) {
            Toast.makeText(this, "没有可用的文件选择器", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_IMPORT || resultCode != RESULT_OK || data == null) {
            return;
        }
        List<Uri> uris = new ArrayList<>();
        ClipData clip = data.getClipData();
        if (clip != null) {
            for (int i = 0; i < clip.getItemCount(); i++) {
                uris.add(clip.getItemAt(i).getUri());
            }
        } else if (data.getData() != null) {
            uris.add(data.getData());
        }
        int imported = 0;
        int failed = 0;
        for (Uri uri : uris) {
            try {
                repository.importUri(uri);
                imported++;
            } catch (Exception e) {
                failed++;
            }
        }
        reloadArchives();
        openArchive = null;
        currentTab = "archives";
        render();
        if (imported > 0) {
            Toast.makeText(this, "已导入 " + imported + " 份档案" +
                    (failed > 0 ? "，失败 " + failed + " 份" : ""), Toast.LENGTH_LONG).show();
        } else {
            Toast.makeText(this, "导入失败：请选择桌面端导出的 JSON 文件", Toast.LENGTH_LONG).show();
        }
    }

    // ---------------------------------------------------------------- 通用组件

    private LinearLayout scrollPage() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Ui.BONE);
        scroll.setFillViewport(true);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(Ui.dp(this, 24), Ui.dp(this, 18),
                Ui.dp(this, 24), Ui.dp(this, 28));
        scroll.addView(page, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        page.setTag(scroll);
        return page;
    }

    private View wrap(LinearLayout page) {
        Object tag = page.getTag();
        return tag instanceof ScrollView ? (ScrollView) tag : page;
    }

    private LinearLayout pageHeader(String eyebrow, String title, String subtitle) {
        LinearLayout block = new LinearLayout(this);
        block.setOrientation(LinearLayout.VERTICAL);
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.TOP);
        top.addView(Ui.eyebrow(this, eyebrow), new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        top.addView(seal("W"));
        block.addView(top);
        block.addView(Ui.display(this, title, 31f, Ui.INK), Ui.withTop(8, this));
        TextView sub = Ui.text(this, subtitle, 12.5f, Ui.MUTED);
        sub.setLineSpacing(Ui.dp(this, 4), 1.0f);
        block.addView(sub, Ui.withTop(6, this));
        return block;
    }

    private LinearLayout headerText(String eyebrow, String title, String subtitle) {
        LinearLayout block = new LinearLayout(this);
        block.setOrientation(LinearLayout.VERTICAL);
        block.addView(Ui.eyebrow(this, eyebrow));
        TextView heading = Ui.display(this, title, 25f, Ui.INK);
        heading.setMaxLines(2);
        block.addView(heading, Ui.withTop(7, this));
        TextView sub = Ui.text(this, subtitle, 10.5f, Ui.MUTED);
        sub.setLineSpacing(Ui.dp(this, 3), 1.0f);
        block.addView(sub, Ui.withTop(6, this));
        return block;
    }

    private TextView seal(String value) {
        TextView seal = Ui.display(this, value, 18f, Ui.BRASS);
        seal.setGravity(Gravity.CENTER);
        seal.setWidth(Ui.dp(this, 36));
        seal.setHeight(Ui.dp(this, 36));
        seal.setBackground(Ui.background(Color.TRANSPARENT, Ui.LINE, 0, this));
        return seal;
    }

    private int totalMessages() {
        int total = 0;
        for (Archive archive : archives) {
            total += archive.messageCount();
        }
        return total;
    }

    private boolean hasDemoArchives() {
        for (Archive archive : archives) {
            if (archive.filePath.contains("demo_")) {
                return true;
            }
        }
        return false;
    }

    private String shortDate(String value) {
        if (value == null || value.length() < 10) {
            return "—";
        }
        return value.substring(5, 10);
    }

    @Override
    public void onBackPressed() {
        if (openArchive != null) {
            openArchive = null;
            render();
            return;
        }
        if (!"home".equals(currentTab)) {
            switchTab("home");
            return;
        }
        super.onBackPressed();
    }
}
