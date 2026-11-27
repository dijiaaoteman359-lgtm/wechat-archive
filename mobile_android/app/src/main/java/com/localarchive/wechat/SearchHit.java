package com.localarchive.wechat;

/** 检索命中结果。 */
public final class SearchHit {
    public final Archive archive;
    public final Message message;

    public SearchHit(Archive archive, Message message) {
        this.archive = archive;
        this.message = message;
    }
}
