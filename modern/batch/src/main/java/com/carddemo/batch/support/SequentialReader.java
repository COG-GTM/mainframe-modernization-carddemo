package com.carddemo.batch.support;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/** Line-per-record sequential input file (a QSAM {@code OPEN INPUT} / {@code READ} loop). */
public final class SequentialReader implements AutoCloseable {

    private final BufferedReader reader;
    private final int recordLength;
    private final String ddName;

    private SequentialReader(BufferedReader reader, int recordLength, String ddName) {
        this.reader = reader;
        this.recordLength = recordLength;
        this.ddName = ddName;
    }

    public static SequentialReader open(Path path, int recordLength, String ddName, String openError) {
        try {
            return new SequentialReader(Files.newBufferedReader(path, StandardCharsets.ISO_8859_1),
                    recordLength, ddName);
        } catch (IOException e) {
            throw Abend.fileStatus(openError, "35");
        }
    }

    /** Returns the next record padded to the record length, or {@code null} at end of file. */
    public String next() {
        try {
            String line = reader.readLine();
            return line == null ? null : FixedWidth.pad(line, recordLength);
        } catch (IOException e) {
            throw Abend.fileStatus("ERROR READING " + ddName + " FILE", "30");
        }
    }

    @Override
    public void close() {
        try {
            reader.close();
        } catch (IOException e) {
            throw Abend.fileStatus("ERROR CLOSING " + ddName + " FILE", "30");
        }
    }
}
