package com.carddemo.batch.job;

/** A migrated batch program. {@link #run()} returns the step return code. */
public interface BatchJob {

    int run();
}
