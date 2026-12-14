package dev.sean.android_todo;

import java.util.ArrayList;
import java.util.List;

final class Tasks {
    private final List<String> records = new ArrayList<>();

    Tasks(String saved) {
        for (String line : saved.split("\n")) {
            if (line.length() > 1) records.add(line);
        }
    }

    int size() {
        return records.size();
    }

    String title(int index) {
        return records.get(index).substring(1);
    }

    boolean done(int index) {
        return records.get(index).startsWith("1");
    }

    void add(String text) {
        String title = text.replace('\n', ' ').trim();
        if (!title.isEmpty()) records.add("0" + title);
    }

    void toggle(int index) {
        records.set(index, (done(index) ? "0" : "1") + title(index));
    }

    void remove(int index) {
        records.remove(index);
    }

    String encode() {
        return String.join("\n", records);
    }
}
