# Onboarding a customer

Describes the activities required to activate a customer, in the recommended order. The procedure is carried out by the Tenant admin.

```flow
lanes: Administrator, Nexum
org 1.1! building Organization | Name and identifying code.
source 1.2! plug Source | SIEM, credentials and severity.
test 2.3 check-circle Connection test | Credentials and permissions.
import 2.4 download First ingestion | For the configured number of hours.
tools 1.5! layers Integrations | EDR, identity, ticketing, threat intelligence.
mentis 1.6! file Mentis customer | Procedures and assets, if Mentis is in use.
users 1.7! users Analyst assignment | Users enabled for the organization.
guard 1.8! shield Guardrails and rules | Limits and rules of the organization.
auto 1.9! spark Automatic analysis | With the chosen minimum severity.
check 1.10! activity Final check | In System status.
org > source
source > test
test > source : Correction
test > import
import > tools
tools > mentis
mentis > users
users > guard
guard > auto
auto > check
```

## 1. Creation of the organization

Select *Organizations › New organization*. The code must be short and upper case, for example *BO* or *ACME*.

## 2. Configuration of the source

In the **Sources** tab select *Add source*, specify the type and enter the credentials. The **minimum permissions** to request from the customer are listed below the form. Main parameters:

- **Minimum severity:** threshold below which incidents are not ingested.
- **First import, hours back:** period to recover at the first ingestion, up to 720 hours.
- **Severity mapping:** to be verified before activation, because it determines the severity of every alarm.

Run **Test connection** before activating the source.

## 3. Integrations

In the **Integrations** tab configure EDR, identity, ticketing and threat intelligence. Integrations are optional, but provide elements not present in the logs. The function **Try a lookup** verifies their operation.

If Mentis is in use, select the **Mentis customer** in *AI analysis › Knowledge*.

## 4. Assignment of the analysts

In *Users and roles* associate the organization with the analysts. Users with *All organizations* are already enabled.

## 5. Instructions and rules

- *AI analysis › Investigation:* describe the customer's ordinary behaviour, for example "sign-ins from Switzerland originate from the Lugano branch".
- *Guardrails › New rule:* define the rules for critical systems, for example *Domain Controller involved → an analyst always decides*.

## 6. Activation of automatic analysis

It is advisable to activate it **last**, after examining the verdicts of some investigations started manually. Start from the severity *High* and extend gradually to the lower levels.

## 7. Final check

In *System status* the source and the AI model must be *Operational*.
