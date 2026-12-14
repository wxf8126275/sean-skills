package dev.sean.android_todo;

public final class Acceptance {
    public static void main(String[] args) {
        Tasks tasks = new Tasks("");
        tasks.add("  整理书架  ");
        tasks.add(" ");
        if (tasks.size() != 1 || !tasks.title(0).equals("整理书架") || tasks.done(0)) {
            throw new AssertionError("A1 新增或空白输入处理失败");
        }
        tasks.toggle(0);
        tasks = new Tasks(tasks.encode());
        if (!tasks.done(0) || !tasks.title(0).equals("整理书架")) {
            throw new AssertionError("A2 完成状态丢失");
        }
        tasks.remove(0);
        if (new Tasks(tasks.encode()).size() != 0) {
            throw new AssertionError("A3 移除失败");
        }
        System.out.println("UNIT OK A1 A2 A3");
    }
}
