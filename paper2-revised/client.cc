//
// Client.cc
// Client module (Hospital Edge Device)
//

#include <omnetpp.h>
#include "FederatedMessage_m.h"

using namespace omnetpp;

class Client : public cSimpleModule
{
private:
    simtime_t localTrainDelay;
    simtime_t securityDelay;
    double updateSize;
    int currentRound;
    double minAccuracy;

protected:
    virtual void initialize() override;
    virtual void handleMessage(cMessage *msg) override;
    virtual void finish() override; 

    void processModel(GlobalModel *gModel);
    void uploadUpdate();
};

Define_Module(Client);

void Client::initialize()
{
    // ✅ Fix: Remove .doubleValue() for simtime_t
    localTrainDelay = par("localTrainDelay");
    securityDelay = par("securityDelay");
    updateSize = par("updateSize");
    minAccuracy = par("minAccuracy");
    currentRound = 0;
}

void Client::handleMessage(cMessage *msg)
{
    if (msg->isSelfMessage()) {
        uploadUpdate();
        delete msg;
    } else {
        GlobalModel *gModel = dynamic_cast<GlobalModel*>(msg);
        if (gModel) {
            currentRound = gModel->getRound();
            EV << "Round " << currentRound << ": Received Global Model. Starting local processing.\n";
            processModel(gModel);
        }
        delete msg;
    }
}

void Client::processModel(GlobalModel *gModel)
{
    simtime_t totalProcessingTime = localTrainDelay;
    EV << "   - Local Training (DT Ensemble): " << localTrainDelay << "s\n";
    recordScalar("localTrainingTime", SIMTIME_DBL(localTrainDelay));

    totalProcessingTime += securityDelay;
    EV << "   - FDP + PQC Encryption (ML-KEM-512): " << securityDelay << "s\n";
    recordScalar("securityTime", SIMTIME_DBL(securityDelay));

    scheduleAt(simTime() + totalProcessingTime, new cMessage("local_processing_done"));
}

void Client::uploadUpdate()
{
    LocalUpdate *lUpdate = new LocalUpdate("LocalUpdate");
    lUpdate->setRound(currentRound);
    lUpdate->setSenderId(getIndex() + 1); 
    lUpdate->setModelSize(static_cast<int>(updateSize));
    lUpdate->setTrainingTime(SIMTIME_DBL(localTrainDelay + securityDelay));
    lUpdate->setAccuracy(uniform(0.85, 0.95)); 

    EV << "   - Uploading update (Size: " << updateSize << "B, Sim. Acc: " << lUpdate->getAccuracy() << ").\n";

    send(lUpdate, "port_out");
}

void Client::finish()
{
    // Optional: Log final statistics
}