package dev.sean.android_todo;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup.LayoutParams;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public final class MainActivity extends Activity {
    private LinearLayout list;
    private Tasks tasks;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        tasks = new Tasks(getPreferences(MODE_PRIVATE).getString("items", ""));
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int margin = Math.round(20 * getResources().getDisplayMetrics().density);
        page.setPadding(margin, margin, margin, margin);
        page.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(margin, margin + insets.getSystemWindowInsetTop(),
                            margin, margin + insets.getSystemWindowInsetBottom());
            return insets;
        });
        TextView heading = new TextView(this);
        heading.setText(getTitle());
        heading.setTextSize(28);
        heading.setTextColor(0xff155643);
        page.addView(heading);
        LinearLayout composer = new LinearLayout(this);
        EditText input = new EditText(this);
        input.setHint("输入待办事项");
        input.setSingleLine(true);
        composer.addView(input, flexible());
        Button add = new Button(this);
        add.setText("添加");
        add.setOnClickListener(view -> {
            String title = input.getText().toString().trim();
            if (title.isEmpty()) {
                input.setError("请输入内容");
                return;
            }
            tasks.add(title);
            input.setText("");
            save();
        });
        composer.addView(add);
        page.addView(composer);
        ScrollView scroll = new ScrollView(this);
        list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);
        page.addView(scroll, new LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(page);
        render();
    }

    private LinearLayout.LayoutParams flexible() {
        return new LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1);
    }

    private void save() {
        getPreferences(MODE_PRIVATE).edit().putString("items", tasks.encode()).apply();
        render();
    }

    private void render() {
        list.removeAllViews();
        if (tasks.size() == 0) {
            TextView empty = new TextView(this);
            empty.setText("还没有待办事项");
            empty.setGravity(Gravity.CENTER);
            list.addView(empty);
        }
        for (int index = 0; index < tasks.size(); index++) {
            list.addView(taskRow(index));
        }
    }

    private LinearLayout taskRow(int index) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        CheckBox item = new CheckBox(this);
        item.setText(tasks.title(index));
        item.setTextSize(17);
        item.setChecked(tasks.done(index));
        item.setOnClickListener(view -> {
            tasks.toggle(index);
            save();
        });
        row.addView(item, flexible());
        Button remove = new Button(this);
        remove.setText("删除");
        remove.setContentDescription("删除 " + tasks.title(index));
        remove.setOnClickListener(view -> {
            tasks.remove(index);
            save();
        });
        row.addView(remove);
        return row;
    }
}
