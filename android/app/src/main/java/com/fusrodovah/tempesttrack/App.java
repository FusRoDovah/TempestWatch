package com.fusrodovah.tempesttrack;

import android.app.Application;

public class App extends Application {
    @Override
    public void onCreate() {
        super.onCreate();
        Host.app = this;
        Visit.plan(this);
    }
}
