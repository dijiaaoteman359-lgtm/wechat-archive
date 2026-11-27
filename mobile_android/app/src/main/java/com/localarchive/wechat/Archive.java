package com.localarchive.wechat;

import java.util.ArrayList;
import java.util.List;

/** 一个由桌面端 JSON 导入的单会话档案。 */
public final class Archive {
    public final String id;
    public final String name;
    public final String exportedAt;
    public final String filePath;
    public final List<Message> messages;

    public Archive(String id, String name, String exportedAt, String filePath, List<Message> messages) {
        this.id = id;
        this.name = name == null || name.isEmpty() ? "未命名会话" : name;
        this.exportedAt = exportedAt == null ? "" : exportedAt;
        this.filePath = filePath == null ? "" : filePath;
        this.messages = messages == null ? new ArrayList<>() : messages;
    }

    public int messageCount() {
        return messages.size();
    }

    public String firstDay() {
        if (messages.isEmpty()) {
            return "";
        }
        return messages.get(0).day();
    }

    public String lastDay() {
        if (messages.isEmpty()) {
            return "";
        }
        return messages.get(messages.size() - 1).day();
    }

    public String spanLabel() {
        if (messages.isEmpty()) {
            return "空档案";
        }
        String first = firstDay();
        String last = lastDay();
        return first.equals(last) ? first : first + " — " + last;
    }
}
