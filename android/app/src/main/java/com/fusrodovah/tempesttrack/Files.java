package com.fusrodovah.tempesttrack;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.TimeUnit;

/** Asks with the system's own window where a new file should go. */
final class Files {
    static final int REQUEST = 7;
    private static final Intent NOTHING = new Intent();
    // Static: the activity may be made again while the window is open.
    private static final SynchronousQueue<Intent> ANSWER = new SynchronousQueue<>();
    private static final Object ONE_AT_A_TIME = new Object();
    private final Activity activity;

    Files(Activity activity) {
        this.activity = activity;
    }

    void answered(int result, Intent data) {
        Intent answer = result == Activity.RESULT_OK && data != null ? data : NOTHING;
        new Thread(() -> {
            try { ANSWER.offer(answer, 5, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
        }).start();
    }

    String chooseTarget(String name, String type) {
        Intent question = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type).putExtra(Intent.EXTRA_TITLE, name);
        synchronized (ONE_AT_A_TIME) {
            activity.runOnUiThread(() -> {
                try {
                    activity.startActivityForResult(question, REQUEST);
                } catch (ActivityNotFoundException none) {
                    answered(Activity.RESULT_CANCELED, null);
                }
            });
            try {
                Intent answer = ANSWER.poll(30, TimeUnit.MINUTES);
                Uri target = answer == null ? null : answer.getData();
                return target == null ? null : target.toString();
            } catch (InterruptedException stopped) {
                return null;
            }
        }
    }

    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] part = new byte[1 << 16];
        for (int size; (size = in.read(part)) > 0; ) out.write(part, 0, size);
    }
}
