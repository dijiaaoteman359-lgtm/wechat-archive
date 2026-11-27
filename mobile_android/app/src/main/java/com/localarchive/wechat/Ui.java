package com.localarchive.wechat;

import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.Spannable;
import android.text.SpannableString;
import android.text.style.BackgroundColorSpan;
import android.text.style.ForegroundColorSpan;
import android.text.style.StyleSpan;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Locale;

/** 与桌面端共享的视觉令牌与基础控件。 */
public final class Ui {
    public static final int BONE = Color.rgb(242, 238, 229);
    public static final int PAPER = Color.rgb(251, 248, 241);
    public static final int INK = Color.rgb(26, 27, 23);
    public static final int BRASS = Color.rgb(138, 106, 59);
    public static final int LINE = Color.rgb(217, 210, 195);
    public static final int MUTED = Color.rgb(103, 101, 93);
    public static final int DANGER = Color.rgb(155, 66, 54);
    public static final int SOFT = Color.rgb(236, 226, 208);

    public static final Typeface BODY = Typeface.create("sans-serif", Typeface.NORMAL);
    public static final Typeface BODY_BOLD = Typeface.create("sans-serif", Typeface.BOLD);
    public static final Typeface DISPLAY = Typeface.create("serif", Typeface.NORMAL);
    public static final Typeface DISPLAY_BOLD = Typeface.create("serif", Typeface.BOLD);

    private Ui() {
    }

    public static int dp(Context context, float value) {
        return (int) (value * context.getResources().getDisplayMetrics().density + 0.5f);
    }

    public static GradientDrawable background(int fill, int stroke, float radiusDp, Context context) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(fill);
        drawable.setCornerRadius(dp(context, radiusDp));
        if (stroke != Color.TRANSPARENT) {
            drawable.setStroke(dp(context, 1), stroke);
        }
        return drawable;
    }

    public static TextView text(Context context, String value, float sizeSp, int color) {
        TextView view = new TextView(context);
        view.setText(value);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp);
        view.setTextColor(color);
        view.setTypeface(BODY);
        view.setLineSpacing(dp(context, 3), 1.0f);
        return view;
    }

    public static TextView display(Context context, String value, float sizeSp, int color) {
        TextView view = text(context, value, sizeSp, color);
        view.setTypeface(DISPLAY);
        return view;
    }

    public static TextView eyebrow(Context context, String value) {
        TextView view = text(context, value.toUpperCase(Locale.ROOT), 9f, BRASS);
        view.setTypeface(Typeface.create("serif", Typeface.NORMAL));
        view.setLetterSpacing(0.16f);
        return view;
    }

    public static TextView primaryButton(Context context, String value) {
        TextView view = text(context, value, 13f, Color.rgb(250, 244, 231));
        view.setTypeface(BODY_BOLD);
        view.setGravity(Gravity.CENTER);
        view.setPadding(dp(context, 16), dp(context, 13), dp(context, 16), dp(context, 13));
        view.setBackground(background(INK, INK, 2, context));
        view.setClickable(true);
        view.setFocusable(true);
        return view;
    }

    public static TextView outlineButton(Context context, String value) {
        TextView view = text(context, value, 13f, INK);
        view.setTypeface(BODY_BOLD);
        view.setGravity(Gravity.CENTER);
        view.setPadding(dp(context, 16), dp(context, 12), dp(context, 16), dp(context, 12));
        view.setBackground(background(Color.TRANSPARENT, LINE, 2, context));
        view.setClickable(true);
        view.setFocusable(true);
        return view;
    }

    public static TextView link(Context context, String value) {
        TextView view = text(context, value, 12f, BRASS);
        view.setTypeface(BODY_BOLD);
        view.setGravity(Gravity.CENTER_VERTICAL);
        view.setPadding(0, dp(context, 4), 0, dp(context, 4));
        view.setClickable(true);
        return view;
    }

    public static LinearLayout card(Context context) {
        LinearLayout layout = new LinearLayout(context);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(dp(context, 18), dp(context, 16), dp(context, 18), dp(context, 16));
        layout.setBackground(background(PAPER, LINE, 2, context));
        return layout;
    }

    public static View divider(Context context) {
        View view = new View(context);
        view.setBackgroundColor(LINE);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 1));
        view.setLayoutParams(params);
        return view;
    }

    public static LinearLayout.LayoutParams lp(int width, int height) {
        return new LinearLayout.LayoutParams(width, height);
    }

    public static LinearLayout.LayoutParams lp(int width, int height, float weight) {
        return new LinearLayout.LayoutParams(width, height, weight);
    }

    public static LinearLayout.LayoutParams withTop(int topDp, Context context) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(context, topDp);
        return params;
    }

    public static SpannableString highlighted(String content, String keyword) {
        SpannableString span = new SpannableString(content);
        String needle = keyword == null ? "" : keyword.trim().toLowerCase(Locale.ROOT);
        if (needle.isEmpty()) {
            return span;
        }
        String lower = content.toLowerCase(Locale.ROOT);
        int from = 0;
        int guard = 0;
        while (guard++ < 20) {
            int index = lower.indexOf(needle, from);
            if (index < 0) {
                break;
            }
            span.setSpan(new BackgroundColorSpan(SOFT), index, index + needle.length(),
                    Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            span.setSpan(new ForegroundColorSpan(INK), index, index + needle.length(),
                    Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            span.setSpan(new StyleSpan(Typeface.BOLD), index, index + needle.length(),
                    Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            from = index + needle.length();
        }
        return span;
    }
}
