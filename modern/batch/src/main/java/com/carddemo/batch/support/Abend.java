package com.carddemo.batch.support;

import java.util.List;

/**
 * Raised where the COBOL program performs {@code 9999-ABEND-PROGRAM}. Carries the lines the
 * program DISPLAYs before abending; the launcher prints them followed by {@code ABENDING PROGRAM}.
 */
public final class Abend extends RuntimeException {

    private final List<String> displayLines;

    public Abend(String... displayLines) {
        super(String.join(" / ", displayLines));
        this.displayLines = List.of(displayLines);
    }

    public static Abend fileStatus(String message, String fileStatus) {
        return new Abend(message, "FILE STATUS IS: NNNN00" + fileStatus);
    }

    public List<String> displayLines() {
        return displayLines;
    }
}
