package com.carddemo.batch;

import com.carddemo.batch.job.BatchJob;
import com.carddemo.batch.job.InterestCalculationJob;
import com.carddemo.batch.job.PostTransactionsJob;
import com.carddemo.batch.job.TransactionReportJob;
import com.carddemo.batch.support.Abend;
import com.carddemo.batch.support.JobEnvironment;
import java.io.PrintStream;
import java.nio.file.Path;
import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/**
 * Command-line launcher standing in for a JCL {@code EXEC PGM=} step.
 *
 * <pre>
 * java -jar carddemo-batch.jar CBTRN02C DALYTRAN=dailytran.txt TRANFILE=transact.txt ...
 * java -jar carddemo-batch.jar CBACT04C PARM=2022071800 TCATBALF=tcatbal.txt ...
 * </pre>
 *
 * The program may also be named by its job (POSTTRAN, INTCALC, TRANREPT). Every other argument is
 * {@code DDNAME=path} or {@code PARM=value}. The exit status is the step return code; an ABEND exits
 * with {@value #ABEND_RETURN_CODE}. Set {@code CARDDEMO_CURRENT_TIMESTAMP} (ISO local date-time) to
 * pin {@code FUNCTION CURRENT-DATE}, e.g. for reproducible runs.
 */
public final class CardDemoBatch {

    public static final int ABEND_RETURN_CODE = 12;
    private static final int USAGE_RETURN_CODE = 16;

    private CardDemoBatch() {
    }

    public static void main(String[] args) {
        System.exit(run(args, System.out, clockFrom(System.getenv("CARDDEMO_CURRENT_TIMESTAMP"))));
    }

    public static int run(String[] args, PrintStream sysout, Clock clock) {
        if (args.length == 0) {
            sysout.println("usage: carddemo-batch <CBTRN02C|CBACT04C|CBTRN03C> [PARM=value] DDNAME=path ...");
            return USAGE_RETURN_CODE;
        }
        Map<String, Path> dds = new HashMap<>();
        String parm = "";
        for (int i = 1; i < args.length; i++) {
            int eq = args[i].indexOf('=');
            if (eq <= 0) {
                sysout.println("Expected DDNAME=path or PARM=value, got: " + args[i]);
                return USAGE_RETURN_CODE;
            }
            String name = args[i].substring(0, eq).toUpperCase(Locale.ROOT);
            String value = args[i].substring(eq + 1);
            if (name.equals("PARM")) {
                parm = value;
            } else {
                dds.put(name, Path.of(value));
            }
        }
        JobEnvironment env = new JobEnvironment(dds, parm, clock, sysout);
        BatchJob job;
        switch (args[0].toUpperCase(Locale.ROOT)) {
            case "CBTRN02C", "POSTTRAN" -> job = new PostTransactionsJob(env);
            case "CBACT04C", "INTCALC" -> job = new InterestCalculationJob(env);
            case "CBTRN03C", "TRANREPT" -> job = new TransactionReportJob(env);
            default -> {
                sysout.println("Unknown program: " + args[0]);
                return USAGE_RETURN_CODE;
            }
        }
        try {
            return job.run();
        } catch (Abend abend) {
            abend.displayLines().forEach(sysout::println);
            sysout.println("ABENDING PROGRAM");
            return ABEND_RETURN_CODE;
        }
    }

    static Clock clockFrom(String pinnedTimestamp) {
        if (pinnedTimestamp == null || pinnedTimestamp.isBlank()) {
            return Clock.systemDefaultZone();
        }
        ZoneId zone = ZoneId.systemDefault();
        return Clock.fixed(LocalDateTime.parse(pinnedTimestamp).atZone(zone).toInstant(), zone);
    }
}
