package com.carddemo.batch.support;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/** Line-per-record sequential output file (a QSAM {@code OPEN OUTPUT} / {@code WRITE}). */
public final class SequentialWriter implements AutoCloseable {

    private final BufferedWriter writer;
    private final int recordLength;
    private final String ddName;

    private SequentialWriter(BufferedWriter writer, int recordLength, String ddName) {
        this.writer = writer;
        this.recordLength = recordLength;
        this.ddName = ddName;
    }

    public static SequentialWriter open(Path path, int recordLength, String ddName, String openError) {
        try {
            return new SequentialWriter(Files.newBufferedWriter(path, StandardCharsets.ISO_8859_1),
                    recordLength, ddName);
        } catch (IOException e) {
            throw Abend.fileStatus(openError, "35");
        }
    }

    /** Writes one fixed-length record, padded or truncated to the record length. */
    public void write(String record, String writeError) {
        try {
            writer.write(FixedWidth.pad(record, recordLength));
            writer.write('\n');
        } catch (IOException e) {
            throw Abend.fileStatus(writeError, "30");
        }
    }

    @Override
    public void close() {
        try {
            writer.close();
        } catch (IOException e) {
            throw Abend.fileStatus("ERROR CLOSING " + ddName + " FILE", "30");
        }
    }
}
