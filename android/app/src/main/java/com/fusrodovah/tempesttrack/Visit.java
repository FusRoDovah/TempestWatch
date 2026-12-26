package com.fusrodovah.tempesttrack;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.util.Log;

/** Android wakes the program about every hour, also when it is closed: news about releases, new data, the sync. */
public class Visit extends JobService {
    private static final int ID = 1;
    private static final long EVERY = 60 * 60 * 1000L;

    static void plan(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler.getPendingJob(ID) != null) return;
        scheduler.schedule(new JobInfo.Builder(ID, new ComponentName(context, Visit.class))
                .setPeriodic(EVERY).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    @Override
    public boolean onStartJob(JobParameters job) {
        new Thread(() -> {
            try {
                Host.start();
                Host.module().callAttr("visit");
            } catch (RuntimeException problem) {
                Log.w("TempestTrack", "The work in the background failed", problem);
            }
            jobFinished(job, false);
        }, "visit").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters job) {
        return false; // the next round comes in an hour
    }
}
