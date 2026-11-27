package com.localarchive.wechat;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * 本地档案仓库。
 *
 * 手机端不直接读取微信数据库；只接收桌面端导出的单会话 JSON。
 * 导入文件会复制到应用私有目录，原文件不被改动。
 */
public final class ArchiveRepository {
    private static final String TAG = "ArchiveRepository";
    private static final String PREFS = "mobile_archive";
    private static final String KEY_SEEDED = "demo_seeded";

    private final Context context;
    private final File archiveDir;
    private final SharedPreferences prefs;

    public ArchiveRepository(Context context) {
        this.context = context.getApplicationContext();
        this.archiveDir = new File(this.context.getFilesDir(), "archives");
        this.prefs = this.context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!archiveDir.exists()) {
            //noinspection ResultOfMethodCallIgnored
            archiveDir.mkdirs();
        }
    }

    public List<Archive> loadAll() {
        seedDemoIfNeeded();
        List<Archive> archives = new ArrayList<>();
        File[] files = archiveDir.listFiles((dir, name) -> name.toLowerCase(Locale.ROOT).endsWith(".json"));
        if (files == null) {
            return archives;
        }
        for (File file : files) {
            try {
                Archive archive = parse(readText(file), file.getName(), file.getAbsolutePath());
                if (archive != null) {
                    archives.add(archive);
                }
            } catch (Exception e) {
                Log.w(TAG, "Skip invalid archive: " + file.getName(), e);
            }
        }
        Collections.sort(archives, new Comparator<Archive>() {
            @Override
            public int compare(Archive a, Archive b) {
                int byDate = b.exportedAt.compareTo(a.exportedAt);
                return byDate != 0 ? byDate : b.name.compareTo(a.name);
            }
        });
        return archives;
    }

    public Archive importUri(Uri uri) throws Exception {
        String raw = readUri(uri);
        Archive parsed = parse(raw, "import.json", "");
        if (parsed == null) {
            throw new IllegalArgumentException("不是有效的桌面端 JSON 档案");
        }
        String safeName = sanitize(parsed.name);
        String filename = safeName + "_" + System.currentTimeMillis() + ".json";
        File target = new File(archiveDir, filename);
        try (FileOutputStream out = new FileOutputStream(target)) {
            out.write(raw.getBytes(StandardCharsets.UTF_8));
        }
        return parse(raw, filename, target.getAbsolutePath());
    }

    public void delete(Archive archive) {
        if (archive == null) {
            return;
        }
        File file = new File(archive.filePath);
        if (file.exists() && file.getParentFile() != null
                && file.getParentFile().getAbsolutePath().equals(archiveDir.getAbsolutePath())) {
            //noinspection ResultOfMethodCallIgnored
            file.delete();
        }
    }

    public void clearAll() {
        File[] files = archiveDir.listFiles();
        if (files != null) {
            for (File file : files) {
                //noinspection ResultOfMethodCallIgnored
                file.delete();
            }
        }
        prefs.edit().putBoolean(KEY_SEEDED, true).apply();
    }

    public List<SearchHit> search(List<Archive> archives, Archive only, String keyword) {
        List<SearchHit> hits = new ArrayList<>();
        String needle = keyword == null ? "" : keyword.trim().toLowerCase(Locale.ROOT);
        if (needle.isEmpty()) {
            return hits;
        }
        for (Archive archive : archives) {
            if (only != null && !only.id.equals(archive.id)) {
                continue;
            }
            for (Message message : archive.messages) {
                if (message.content.toLowerCase(Locale.ROOT).contains(needle)
                        || message.sender.toLowerCase(Locale.ROOT).contains(needle)) {
                    hits.add(new SearchHit(archive, message));
                    if (hits.size() >= 200) {
                        return hits;
                    }
                }
            }
        }
        return hits;
    }

    private Archive parse(String raw, String fallbackName, String path) {
        try {
            JSONObject root = new JSONObject(raw);
            JSONArray messages = root.optJSONArray("messages");
            if (messages == null && root.optJSONObject("chat") == null) {
                return null;
            }
            JSONObject chat = root.optJSONObject("chat");
            String name = chat == null ? "" : chat.optString("name", "");
            if (name.isEmpty()) {
                name = fallbackName.replace(".json", "");
            }
            String exportedAt = root.optString("exported_at", "");
            List<Message> list = new ArrayList<>();
            if (messages != null) {
                for (int i = 0; i < messages.length(); i++) {
                    JSONObject item = messages.optJSONObject(i);
                    if (item == null) {
                        continue;
                    }
                    list.add(new Message(
                            item.optString("time", ""),
                            item.optString("type", ""),
                            item.optString("sender", ""),
                            item.optString("content", "")
                    ));
                }
            }
            return new Archive(
                    fallbackName + "|" + path,
                    name,
                    exportedAt,
                    path,
                    list
            );
        } catch (Exception e) {
            return null;
        }
    }

    private void seedDemoIfNeeded() {
        if (prefs.getBoolean(KEY_SEEDED, false)) {
            return;
        }
        try {
            String[] assets = context.getAssets().list("");
            if (assets != null) {
                for (String asset : assets) {
                    if (!asset.endsWith(".json")) {
                        continue;
                    }
                    File target = new File(archiveDir, asset);
                    if (target.exists()) {
                        continue;
                    }
                    try (InputStream in = context.getAssets().open(asset);
                         FileOutputStream out = new FileOutputStream(target)) {
                        copy(in, out);
                    }
                }
            }
            prefs.edit().putBoolean(KEY_SEEDED, true).apply();
        } catch (Exception e) {
            Log.w(TAG, "Demo seed failed", e);
        }
    }

    private String readUri(Uri uri) throws Exception {
        try (InputStream in = context.getContentResolver().openInputStream(uri)) {
            if (in == null) {
                throw new IllegalArgumentException("无法读取文件");
            }
            return readText(in);
        }
    }

    private String readText(File file) throws Exception {
        try (InputStream in = new java.io.FileInputStream(file)) {
            return readText(in);
        }
    }

    private String readText(InputStream in) throws Exception {
        StringBuilder builder = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(in, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                builder.append(line).append('\n');
            }
        }
        return builder.toString();
    }

    private void copy(InputStream in, FileOutputStream out) throws Exception {
        byte[] buffer = new byte[8192];
        int read;
        while ((read = in.read(buffer)) > 0) {
            out.write(buffer, 0, read);
        }
    }

    private String sanitize(String name) {
        String value = name.replaceAll("[\\\\/:*?\"<>|\\r\\n]+", "_").trim();
        if (value.length() > 32) {
            value = value.substring(0, 32);
        }
        return value.isEmpty() ? "archive" : value;
    }

    public static String nowLabel() {
        return new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.CHINA).format(new Date());
    }
}
