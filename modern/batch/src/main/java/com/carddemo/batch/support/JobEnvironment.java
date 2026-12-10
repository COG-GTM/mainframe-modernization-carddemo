package com.carddemo.batch.support;

import java.io.PrintStream;
import java.nio.file.Path;
import java.time.Clock;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Map;

/**
 * What the JCL step gives a program: DD name to file bindings, the {@code PARM=} string, SYSOUT for
 * DISPLAY output, and the clock behind {@code FUNCTION CURRENT-DATE}.
 */
public record JobEnvironment(Map<String, Path> dds, String parm, Clock clock, PrintStream sysout) {

    private static final DateTimeFormatter DB2_TIMESTAMP =
            DateTimeFormatter.ofPattern("yyyy-MM-dd-HH.mm.ss.SS'0000'");

    public JobEnvironment {
        dds = Map.copyOf(dds);
        parm = parm == null ? "" : parm;
    }

    /** Resolves a DD name; a missing binding fails like an OPEN against an absent dataset. */
    public Path dd(String ddName, String openError) {
        Path path = dds.get(ddName);
        if (path == null) {
            throw Abend.fileStatus(openError, "35");
        }
        return path;
    }

    public void display(String line) {
        sysout.println(line);
    }

    /** {@code Z-GET-DB2-FORMAT-TIMESTAMP}: {@code YYYY-MM-DD-HH.MM.SS.hh0000}. */
    public String db2Timestamp() {
        return LocalDateTime.now(clock).format(DB2_TIMESTAMP);
    }
}
