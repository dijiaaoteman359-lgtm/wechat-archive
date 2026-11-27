package com.localarchive.wechat;

import java.util.ArrayList;
import java.util.List;

/** 一条只读聊天消息。 */
public final class Message {
    public final String time;
    public final String type;
    public final String sender;
    public final String content;

    public Message(String time, String type, String sender, String content) {
        this.time = time == null ? "" : time;
        this.type = type == null ? "" : type;
        this.sender = sender == null ? "" : sender;
        this.content = content == null ? "" : content;
    }

    public String day() {
        return time.length() >= 10 ? time.substring(0, 10) : time;
    }
}
